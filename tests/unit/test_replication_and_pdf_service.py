"""Unit tests for SFTP backup replication service and Jinja2/WeasyPrint PDF service."""

import hashlib
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.enums import DBMSId, EstadoGeneral, TipoAcceso
from app.core.security.encryption import encrypt_password
from app.models.backup_models import PoliticaRespaldo, Respaldo, RutaRespaldo
from app.models.infrastructure_models import BaseDeDatos, CredencialAcceso, InstanciaDBMS, Servidor
from app.services.backups import replication_service
from app.services.reports import pdf_service


def _seed_backup_graph(db_session, admin_user):
    srv_src = Servidor(
        nombre_servidor="srv-src",
        direccion_ip="10.1.0.10",
        es_legacy=False,
        id_nivel_criticidad=3,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    srv_dst = Servidor(
        nombre_servidor="srv-dst",
        direccion_ip="10.1.0.20",
        es_legacy=False,
        id_nivel_criticidad=3,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add_all([srv_src, srv_dst])
    db_session.commit()
    db_session.refresh(srv_src)
    db_session.refresh(srv_dst)

    cred_src = CredencialAcceso(
        usuario="src_ssh",
        password_hash=encrypt_password("pw1"),
        id_tipo_acceso=TipoAcceso.SSH,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv_src.id_servidor,
    )
    cred_dst = CredencialAcceso(
        usuario="dst_ssh",
        password_hash=encrypt_password("pw2"),
        id_tipo_acceso=TipoAcceso.SSH,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv_dst.id_servidor,
    )
    inst = InstanciaDBMS(
        nombre_instancia="mysql_src",
        puerto=3306,
        id_servidor=srv_src.id_servidor,
        id_dbms=DBMSId.MYSQL8,
        id_estado_instancia=EstadoGeneral.ACTIVO,
    )
    ruta_dst = RutaRespaldo(
        descripcion_ruta="Bóveda Externa",
        path="/mnt/replicas",
        id_servidor=srv_dst.id_servidor,
        id_tipo_almacenamiento=1,
        id_estado_ruta=EstadoGeneral.ACTIVO,
    )
    politica = PoliticaRespaldo(
        nombre_politica="Diaria",
        frecuencia_horas=24,
        retencion_dias=7,
        id_tipo_respaldo=1,
        id_estado_politica=EstadoGeneral.ACTIVO,
    )
    db_session.add_all([cred_src, cred_dst, inst, ruta_dst, politica])
    db_session.commit()
    db_session.refresh(inst)
    db_session.refresh(ruta_dst)
    db_session.refresh(politica)

    bd = BaseDeDatos(
        nombre_base="erp_db",
        tamano_mb=Decimal("50.00"),
        id_instancia=inst.id_instancia,
        id_estado_bd=EstadoGeneral.ACTIVO,
    )
    db_session.add(bd)
    db_session.commit()
    db_session.refresh(bd)

    payload_bytes = b"-- SQL DUMP CONTENT --\nSELECT 1;\n"
    sha256_hex = hashlib.sha256(payload_bytes).hexdigest()

    respaldo = Respaldo(
        nombre_archivo="erp_db_2026.sql",
        tamano_mb=Decimal("0.01"),
        hash_integridad=sha256_hex,
        path_fisico_origen="/var/backups/erp_db_2026.sql",
        ubicacion_actual="Origen",
        ip_almacenado_actual=srv_src.direccion_ip,
        path_fisico_actual="/var/backups/erp_db_2026.sql",
        id_base_datos=bd.id_base_datos,
        id_politica=politica.id_politica,
        id_estado_ejecucion=EstadoGeneral.EXITO,
    )
    db_session.add(respaldo)
    db_session.commit()
    db_session.refresh(respaldo)
    return respaldo, ruta_dst, payload_bytes, sha256_hex


def test_download_to_local_verifies_hash_and_updates_db(db_session, admin_user, tmp_path):
    respaldo, _, payload_bytes, sha256_hex = _seed_backup_graph(db_session, admin_user)

    fake_sftp = MagicMock()
    fake_sftp.get.side_effect = lambda remote, local: open(local, "wb").write(payload_bytes)
    fake_ssh = MagicMock()
    fake_ssh.open_sftp.return_value = fake_sftp

    with (
        patch.object(replication_service, "LOCAL_BACKUPS_DIR", str(tmp_path)),
        patch.object(replication_service, "get_ssh_connection", return_value=fake_ssh),
    ):
        result = replication_service.download_to_local(db_session, respaldo.id_respaldo, admin_user.id_usuario)

    assert result["success"] is True
    assert result["hash"] == sha256_hex
    db_session.refresh(respaldo)
    assert respaldo.ubicacion_actual == "Descargado"
    assert respaldo.ip_almacenado_actual == "127.0.0.1"


def test_download_to_local_rejects_corrupted_hash_and_cleans_file(db_session, admin_user, tmp_path):
    respaldo, _, _, _ = _seed_backup_graph(db_session, admin_user)

    fake_sftp = MagicMock()
    fake_sftp.get.side_effect = lambda remote, local: open(local, "wb").write(b"CORRUPTED DATA")
    fake_ssh = MagicMock()
    fake_ssh.open_sftp.return_value = fake_sftp

    with (
        patch.object(replication_service, "LOCAL_BACKUPS_DIR", str(tmp_path)),
        patch.object(replication_service, "get_ssh_connection", return_value=fake_ssh),
    ):
        with pytest.raises(HTTPException) as exc_info:
            replication_service.download_to_local(db_session, respaldo.id_respaldo, admin_user.id_usuario)

    assert exc_info.value.status_code == 400
    assert not (tmp_path / respaldo.nombre_archivo).exists()


def test_replicate_to_external_transfers_and_cleans_temp(db_session, admin_user, tmp_path):
    respaldo, ruta_dst, payload_bytes, sha256_hex = _seed_backup_graph(db_session, admin_user)

    sftp_src = MagicMock()
    sftp_src.get.side_effect = lambda remote, local: open(local, "wb").write(payload_bytes)
    sftp_dst = MagicMock()

    ssh_src = MagicMock()
    ssh_src.open_sftp.return_value = sftp_src
    ssh_dst = MagicMock()
    ssh_dst.open_sftp.return_value = sftp_dst

    with (
        patch.object(replication_service, "LOCAL_BACKUPS_DIR", str(tmp_path)),
        patch.object(replication_service, "get_ssh_connection", side_effect=[ssh_src, ssh_dst]),
    ):
        result = replication_service.replicate_to_external(
            db_session, respaldo.id_respaldo, ruta_dst.id_ruta, admin_user.id_usuario
        )

    assert result["success"] is True
    assert result["hash"] == sha256_hex
    assert result["destination_path"] == "/mnt/replicas/erp_db_2026.sql"
    sftp_dst.put.assert_called_once()
    assert not (tmp_path / "temp" / respaldo.nombre_archivo).exists()


def test_pdf_service_renders_all_four_jinja_templates():
    fake_pdf = b"%PDF-1.4\n%%EOF"
    mock_html_cls = MagicMock()
    mock_html_cls.return_value.write_pdf.return_value = fake_pdf

    with patch.object(pdf_service, "HTML", mock_html_cls):
        out1 = pdf_service.generate_db_inventory_pdf(
            [{"ip": "10.0.0.1", "motor": "MySQL 8", "nombre": "ventas", "tamano_mb": 120.5}],
            120.5,
            "Admin SRE",
        )
        out2 = pdf_service.generate_general_sre_pdf(
            [{"nombre": "srv-1", "ip": "10.0.0.1", "cpu": 15.0, "ram": 40.0, "criticidad": "Alto", "status_sre": "healthy"}],
            [{"ip": "10.0.0.1", "motor": "MySQL 8", "nombre": "ventas", "tamano_mb": "120.50"}],
            total_alerts=2,
            usuario_nombre="Admin SRE",
        )
        out3 = pdf_service.generate_sre_sla_pdf(
            [{"nombre": "srv-1", "ip": "10.0.0.1", "total_checks": 100, "success_checks": 99, "failed_checks": 1, "sla_percent": 99.0}],
            [{"fecha": "2026-12-20 10:00:00", "servidor": "srv-1", "ip": "10.0.0.1", "descripcion": "CPU alta", "nivel_alerta": "Crítico", "estado": "Abierta"}],
            average_sla=99.0,
            total_incidents=1,
            total_days=30,
            lowest_sla_srv="srv-1 (99.0%)",
            usuario_nombre="Admin SRE",
        )
        out4 = pdf_service.generate_backup_report_pdf(
            [{"servidor": "srv-1", "ip": "10.0.0.1", "motor": "MySQL 8", "nombre_archivo": "dump.sql", "tamano_mb": 55.2, "estado_ejecucion": "Éxito", "fecha_descubrimiento": "2026-12-20"}],
            55.2,
            "Admin SRE",
        )

    assert out1 == fake_pdf
    assert out2 == fake_pdf
    assert out3 == fake_pdf
    assert out4 == fake_pdf
    assert mock_html_cls.call_count == 4
