"""Unit tests for scheduler_tasks and db_unified_service."""

from unittest.mock import MagicMock, patch

from app.core.enums import DBMSId, EstadoGeneral, TipoAcceso
from app.core.security.encryption import encrypt_password
from app.models.infrastructure_models import CredencialAcceso, InstanciaDBMS, Servidor
from app.models.monitoring_persistence_models import Alerta, Metrica, Monitoreo
from app.services.monitoring import scheduler_tasks
from app.services.monitoring.db_unified_service import (
    LIVE_DB_CACHE,
    get_db_health_status,
    get_db_metrics_by_engine,
)


def _setup_server_and_instance(db_session, dbms_id: int = DBMSId.MYSQL8):
    srv = Servidor(
        nombre_servidor=f"srv-db-{dbms_id}",
        direccion_ip=f"10.88.0.{dbms_id}",
        es_legacy=False,
        monitoreo_host=True,
        monitoreo_db=True,
        id_nivel_criticidad=4,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    cred_ssh = CredencialAcceso(
        usuario="ssh_mon",
        password_hash=encrypt_password("ssh_pw"),
        id_tipo_acceso=TipoAcceso.SSH,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv.id_servidor,
    )
    cred_db = CredencialAcceso(
        usuario="db_mon",
        password_hash=encrypt_password("db_pw"),
        id_tipo_acceso=TipoAcceso.DB_NATIVE,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv.id_servidor,
    )
    inst = InstanciaDBMS(
        nombre_instancia=f"inst_{dbms_id}",
        puerto=3306,
        id_servidor=srv.id_servidor,
        id_dbms=dbms_id,
        id_estado_instancia=EstadoGeneral.ACTIVO,
    )
    db_session.add_all([cred_ssh, cred_db, inst])
    db_session.commit()
    db_session.refresh(cred_ssh)
    db_session.refresh(cred_db)
    db_session.refresh(inst)
    return srv, cred_ssh, cred_db, inst


def test_monitor_db_task_success_and_high_capacity_alert(db_session, seed_catalogs):
    srv, _, cred_db, inst = _setup_server_and_instance(db_session, DBMSId.MYSQL8)
    LIVE_DB_CACHE.pop(inst.id_instancia, None)

    mock_metrics = {
        "grupo_a": {
            "status": "online",
            "uptime": 3600,
            "threads_connected": 95,
            "max_connections": 100,
            "connection_usage_percent": 95.0,
        },
        "grupo_b": {
            "threads_running": 4,
            "questions": 1200,
            "queries_per_second": 12.5,
            "slow_queries": 1,
            "table_locks_waited": 0,
        },
        "grupo_c": {
            "innodb_row_lock_waits": 0,
            "innodb_row_lock_time_avg": 0,
            "innodb_buffer_pool_pages_dirty": 2,
            "innodb_buffer_pool_hit_ratio": 99.4,
        },
    }

    with (
        patch.object(scheduler_tasks, "SessionLocal", return_value=db_session),
        patch.object(db_session, "close"),
        patch.object(scheduler_tasks, "run_mysql8_modular_monitoring", return_value=mock_metrics),
    ):
        scheduler_tasks.monitor_db_task(inst.id_instancia, cred_db.id_credencial)

    assert inst.id_instancia in LIVE_DB_CACHE
    assert LIVE_DB_CACHE[inst.id_instancia].startswith("online|3600|95|100|95.0|")

    # Should persist threshold metric and critical alert
    assert db_session.query(Metrica).count() == 1
    alerts = db_session.query(Alerta).filter_by(id_servidor=srv.id_servidor).all()
    assert len(alerts) == 1
    assert "95.0%" in alerts[0].descripcion

    # Health status decodes piped cache as critical
    health = get_db_health_status(db_session, inst.id_instancia)
    assert health["status"] == "critical"
    assert health["metrics"]["capacity_pct"] == 95.0


def test_monitor_db_task_error_marks_offline_and_creates_fatal_alert(db_session, seed_catalogs):
    srv, _, cred_db, inst = _setup_server_and_instance(db_session, DBMSId.ORACLE)
    LIVE_DB_CACHE.pop(inst.id_instancia, None)

    with (
        patch.object(scheduler_tasks, "SessionLocal", return_value=db_session),
        patch.object(db_session, "close"),
        patch.object(
            scheduler_tasks,
            "run_oracle_modular_monitoring",
            return_value={"error": "ORA-12541: TNS:no listener"},
        ),
    ):
        scheduler_tasks.monitor_db_task(inst.id_instancia, cred_db.id_credencial)

    assert LIVE_DB_CACHE[inst.id_instancia].startswith("offline|")
    alerts = db_session.query(Alerta).filter_by(id_servidor=srv.id_servidor).all()
    assert len(alerts) == 1
    assert "NO RESPONDE" in alerts[0].descripcion


def test_bulk_monitor_by_criticality_submits_ssh_and_db_tasks(db_session, seed_catalogs):
    srv, cred_ssh, cred_db, inst = _setup_server_and_instance(db_session, DBMSId.MYSQL5)
    # Whitelist server in Monitoreo table for host monitoring
    db_session.add(Monitoreo(id_servidor=srv.id_servidor, id_estado_monitoreo=EstadoGeneral.EXITO))
    db_session.commit()

    submitted = []
    fake_executor = MagicMock()
    fake_executor.submit.side_effect = lambda fn, *args: submitted.append((fn.__name__, args))

    with (
        patch.object(scheduler_tasks, "SessionLocal", return_value=db_session),
        patch.object(db_session, "close"),
        patch("app.core.scheduler_manager.scheduler_executor", fake_executor),
    ):
        scheduler_tasks.bulk_monitor_by_criticality(4)

    assert ("monitor_ssh_task", (srv.id_servidor, cred_ssh.id_credencial)) in submitted
    assert ("monitor_db_task", (inst.id_instancia, cred_db.id_credencial)) in submitted


def test_get_db_metrics_by_engine_mysql_and_mongodb():
    # MySQL mocked session
    mysql_sess = MagicMock()
    mysql_sess.execute.side_effect = [
        MagicMock(),  # SELECT 1
        MagicMock(fetchone=MagicMock(return_value=("max_connections", "200"))),
        MagicMock(fetchone=MagicMock(return_value=("Threads_connected", "50"))),
        MagicMock(scalar=MagicMock(return_value=2)),
        MagicMock(fetchone=MagicMock(return_value=("Innodb_buffer_pool_read_requests", "12345"))),
    ]
    m_metrics = get_db_metrics_by_engine("MySQL", mysql_sess, criticality_id=4)
    assert m_metrics["ping"] == 1
    assert m_metrics["capacity_pct"] == 25.0
    assert m_metrics["stuck_processes"] == 2
    assert m_metrics["specific_value"] == 12345.0

    # MongoDB mocked client
    mongo_client = MagicMock()
    mongo_client.execute.return_value = MagicMock()
    mongo_client.admin.command.return_value = {"connections": {"current": 10, "available": 90}}
    mongo_metrics = get_db_metrics_by_engine("MongoDB", mongo_client, criticality_id=2)
    assert mongo_metrics["ping"] == 1
    assert mongo_metrics["capacity_pct"] == 10.0
