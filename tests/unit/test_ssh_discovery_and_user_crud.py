"""Unit tests for ssh_service discovery/summary flows and user_crud operations."""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from app.core.enums import DBMSId, EstadoGeneral, TipoAcceso
from app.core.security.encryption import encrypt_password
from app.models.backup_models import RutaRespaldo
from app.models.infrastructure_models import BaseDeDatos, CredencialAcceso, InstanciaDBMS, Servidor
from app.models.monitoring_persistence_models import Monitoreo
from app.schemas import RoleCreate, UserPasswordUpdate, UserUpdate
from app.services.monitoring import ssh_service
from app.services.security import user_crud


def test_user_crud_roles_password_and_email_ops(db_session, seed_catalogs, regular_user):
    # Roles CRUD
    new_role = user_crud.create_role(db_session, RoleCreate(nombre_rol="SRE Viewer"))
    assert new_role.id_rol is not None
    assert any(r.nombre_rol == "SRE Viewer" for r in user_crud.get_roles(db_session))
    assert user_crud.delete_role(db_session, new_role.id_rol) is True
    assert user_crud.delete_role(db_session, 99999) is False

    # Update user by ID and by email
    updated = user_crud.update_user(
        db_session,
        regular_user.id_usuario,
        UserUpdate(email=regular_user.email, nombres="OpUpdated", apellidos="Tester"),
    )
    assert updated.nombres == "OpUpdated"

    updated2 = user_crud.update_user_by_email(
        db_session,
        regular_user.email,
        UserUpdate(email=regular_user.email, nombres="OpEmail", apellidos="Tester"),
    )
    assert updated2.nombres == "OpEmail"

    # Password update rejects wrong old password and accepts right one
    wrong = user_crud.update_user_password(
        db_session,
        regular_user.id_usuario,
        UserPasswordUpdate(old_password="WrongOld!", new_password="NewPassword#2026"),
    )
    assert wrong is False

    ok = user_crud.update_user_password(
        db_session,
        regular_user.id_usuario,
        UserPasswordUpdate(old_password="OperatorPass123!", new_password="NewPassword#2026"),
    )
    assert ok is True
    assert user_crud.update_user_password(
        db_session, 99999, UserPasswordUpdate(old_password="a", new_password="b")
    ) is None

    # Delete by email
    assert user_crud.delete_user_by_email(db_session, regular_user.email) is True
    assert user_crud.delete_user_by_email(db_session, regular_user.email) is False


def test_ssh_service_filesystems_cron_and_server_backup_discovery(
    db_session, seed_catalogs, admin_user, mock_ssh_client
):
    srv = Servidor(
        nombre_servidor="srv-disc-01",
        direccion_ip="10.44.0.10",
        es_legacy=False,
        id_nivel_criticidad=3,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    cred = CredencialAcceso(
        usuario="disc_ssh",
        password_hash=encrypt_password("pw"),
        id_tipo_acceso=TipoAcceso.SSH,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv.id_servidor,
    )
    ruta = RutaRespaldo(
        descripcion_ruta="Backups Dir",
        path="/var/backups/db",
        id_servidor=srv.id_servidor,
        id_tipo_almacenamiento=1,
        id_estado_ruta=EstadoGeneral.ACTIVO,
    )
    inst = InstanciaDBMS(
        nombre_instancia="mysql_main",
        puerto=3306,
        id_servidor=srv.id_servidor,
        id_dbms=DBMSId.MYSQL8,
        id_estado_instancia=EstadoGeneral.ACTIVO,
    )
    db_session.add_all([cred, ruta, inst])
    db_session.commit()
    db_session.refresh(cred)
    db_session.refresh(ruta)
    db_session.refresh(inst)

    bd = BaseDeDatos(
        nombre_base="nomina",
        tamano_mb=Decimal("80.00"),
        id_instancia=inst.id_instancia,
        id_estado_bd=EstadoGeneral.ACTIVO,
    )
    db_session.add(bd)
    db_session.commit()

    ssh = mock_ssh_client(
        {
            "df -h": "Filesystem Size Used Avail Use% Mounted on\n/dev/vda1 50G 10G 40G 20% /\n",
            "crontab -l": "@hourly /opt/hourly.sh\n0 */4 * * * /opt/four_hour.sh\n",
            "find /var/backups/db": (
                "/var/backups/db/nomina_2026.sql|10485760\n"
                "/var/backups/db/orphan_extra.sql|2097152\n"
            ),
        }
    )

    with patch.object(ssh_service, "get_ssh_connection", return_value=ssh):
        fs_res = ssh_service.run_filesystem_discovery(db_session, srv.id_servidor)
        cron_res = ssh_service.run_cron_discovery(db_session, srv.id_servidor, cred.id_credencial)
        bkp_res = ssh_service.run_server_integrated_file_discovery(
            db_session, srv.id_servidor, cred.id_credencial, ruta.id_ruta, admin_user.id_usuario
        )

    assert len(fs_res["filesystems"]) == 1
    assert cron_res["tareas_encontradas"] == 2
    assert cron_res["sugerencias"][0]["frecuencia_sugerida_horas"] == 1
    assert cron_res["sugerencias"][1]["frecuencia_sugerida_horas"] == 4

    # 1 matched DB ('nomina') + 1 orphan file ('orphan_extra.sql')
    assert len(bkp_res) == 2
    assert bkp_res[0]["nombre_base"] == "nomina"
    assert bkp_res[0]["archivo_encontrado"] is True
    assert bkp_res[0]["tamano_encontrado_mb"] == 10.0
    assert bkp_res[1]["base_datos_id"] == 0


def test_global_health_summary_counts_healthy_servers(db_session, seed_catalogs):
    srv = Servidor(
        nombre_servidor="srv-sum-01",
        direccion_ip="10.44.0.20",
        es_legacy=False,
        id_nivel_criticidad=2,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    db_session.add(
        Monitoreo(
            id_servidor=srv.id_servidor,
            id_estado_monitoreo=EstadoGeneral.EXITO,
            fecha_inicio=datetime.now(timezone.utc),
        )
    )
    db_session.commit()

    # Normalize naive SQLite timestamp inside summary if needed
    with patch.object(ssh_service, "datetime") as mock_dt:
        mock_dt.now.return_value = datetime.now(timezone.utc).replace(tzinfo=None)
        summary = ssh_service.get_global_health_summary(db_session)

    assert summary["total_active_servers"] == 1
    assert summary["healthy"] == 1
