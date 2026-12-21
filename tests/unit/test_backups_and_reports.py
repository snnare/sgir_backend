"""Unit & API tests for backup retention policy and offline reporting endpoints."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

from app.models.backup_models import PoliticaRespaldo, Respaldo
from app.models.infrastructure_models import BaseDeDatos, InstanciaDBMS, Servidor
from app.models.user_models import UserStatus
from app.services.backups.retention_manager import run_backup_retention_policy


def _create_sample_database(db_session):
    srv = Servidor(
        nombre_servidor="srv-db-01",
        direccion_ip="10.10.0.5",
        es_legacy=False,
        id_nivel_criticidad=3,
        id_estado_servidor=1,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    inst = InstanciaDBMS(
        nombre_instancia="mysql_prod",
        puerto=3306,
        id_servidor=srv.id_servidor,
        id_dbms=3,
        id_estado_instancia=1,
    )
    db_session.add(inst)
    db_session.commit()
    db_session.refresh(inst)

    bd = BaseDeDatos(
        nombre_base="finanzas_db",
        tamano_mb=Decimal("256.50"),
        id_instancia=inst.id_instancia,
        id_estado_bd=1,
    )
    db_session.add(bd)
    db_session.commit()
    db_session.refresh(bd)
    return srv, inst, bd


def test_backup_retention_policy_marks_only_expired_records(db_session, seed_catalogs):
    _, _, bd = _create_sample_database(db_session)

    politica = PoliticaRespaldo(
        nombre_politica="Retención 7 días",
        frecuencia_horas=24,
        retencion_dias=7,
        id_tipo_respaldo=1,
        id_estado_politica=1,
    )
    db_session.add(politica)
    db_session.commit()
    db_session.refresh(politica)

    now_utc = datetime.now(timezone.utc)
    old_backup = Respaldo(
        nombre_archivo="finanzas_old.sql.gz",
        tamano_mb=Decimal("100.00"),
        fecha_inicio=now_utc - timedelta(days=10),
        id_base_datos=bd.id_base_datos,
        id_politica=politica.id_politica,
        id_estado_ejecucion=4,
    )
    fresh_backup = Respaldo(
        nombre_archivo="finanzas_new.sql.gz",
        tamano_mb=Decimal("110.00"),
        fecha_inicio=now_utc - timedelta(days=2),
        id_base_datos=bd.id_base_datos,
        id_politica=politica.id_politica,
        id_estado_ejecucion=4,
    )
    db_session.add_all([old_backup, fresh_backup])
    db_session.commit()

    # Note: SQLite returns naive datetimes; normalize if needed or test with UTC-aware values
    # We patch datetime in retention_manager only if SQLite strips tzinfo; check directly first:
    old_backup.fecha_inicio = (now_utc - timedelta(days=10)).replace(tzinfo=None)
    fresh_backup.fecha_inicio = (now_utc - timedelta(days=2)).replace(tzinfo=None)
    db_session.commit()

    # Verify behavior when comparing against naive SQLite timestamps by aligning `ahora`
    with patch("app.services.backups.retention_manager.datetime") as mock_dt:
        mock_dt.now.return_value = now_utc.replace(tzinfo=None)
        expired_count = run_backup_retention_policy(db_session)

    assert expired_count == 1
    expirado_status = db_session.query(UserStatus).filter_by(nombre_estado="Expirado").first()
    assert expirado_status is not None

    db_session.refresh(old_backup)
    db_session.refresh(fresh_backup)
    assert old_backup.id_estado_ejecucion == expirado_status.id_estado
    assert fresh_backup.id_estado_ejecucion == 4


def test_assets_reports_require_authentication(client):
    assert client.get("/sgir/v1/assets/csv").status_code == 401
    assert client.get("/sgir/v1/assets/pdf-offline").status_code == 401


def test_assets_csv_offline_report(client, db_session, admin_headers):
    _create_sample_database(db_session)

    res = client.get("/sgir/v1/assets/csv", headers=admin_headers)
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/csv")
    csv_text = res.content.decode("utf-8-sig")
    assert "Direccion IP,Motor DBMS,Base de Datos,Tamano (MB)" in csv_text
    assert "10.10.0.5,MySQL 8,finanzas_db,256.50" in csv_text


def test_assets_pdf_offline_report_with_mocked_weasyprint(client, db_session, admin_headers):
    _create_sample_database(db_session)

    fake_pdf = b"%PDF-1.4\n%mocked-sgir-report\n%%EOF"
    with patch("app.services.reports.pdf_service.generate_db_inventory_pdf", return_value=fake_pdf) as mock_gen:
        res = client.get("/sgir/v1/assets/pdf-offline", headers=admin_headers)

    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.content == fake_pdf
    mock_gen.assert_called_once()
    databases_arg, total_size_arg, _ = mock_gen.call_args.args
    assert len(databases_arg) == 1
    assert databases_arg[0]["nombre"] == "finanzas_db"
    assert total_size_arg == 256.5
