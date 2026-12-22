"""Unit tests for MySQL 5, MySQL 8, MongoDB, and Oracle monitoring collector services."""

from unittest.mock import MagicMock, patch

from app.core.enums import DBMSId, EstadoGeneral, TipoAcceso
from app.core.security.encryption import encrypt_password
from app.models.infrastructure_models import CredencialAcceso, InstanciaDBMS, Servidor
from app.services.monitoring.mongodb import mongodb_service
from app.services.monitoring.mysql5 import mysql5_service
from app.services.monitoring.mysql8 import mysql8_service
from app.services.monitoring.oracle import oracle_monitoring_service


def _seed_instance(db_session, dbms_id: int, criticality: int = 4):
    srv = Servidor(
        nombre_servidor=f"srv-col-{dbms_id}",
        direccion_ip=f"10.77.0.{dbms_id}",
        es_legacy=False,
        id_nivel_criticidad=criticality,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    cred = CredencialAcceso(
        usuario="mon_db",
        password_hash=encrypt_password("mon_pass"),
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
    db_session.add_all([cred, inst])
    db_session.commit()
    db_session.refresh(cred)
    db_session.refresh(inst)
    return srv, cred, inst


def test_mysql5_metrics_online_offline_and_discovery():
    sess = MagicMock()
    sess.execute.side_effect = [
        MagicMock(),  # SELECT 1
        MagicMock(
            fetchall=MagicMock(
                return_value=[
                    ("Uptime", "100"),
                    ("Threads_connected", "20"),
                    ("Threads_running", "3"),
                    ("Questions", "500"),
                    ("Slow_queries", "2"),
                    ("Table_locks_waited", "1"),
                    ("Innodb_row_lock_waits", "0"),
                ]
            )
        ),
        MagicMock(fetchone=MagicMock(return_value=("max_connections", "100"))),
    ]
    res = mysql5_service.get_mysql5_metrics(sess)
    assert res.status == "online"
    assert res.queries_per_second == 5.0
    assert res.connection_usage_percent == 20.0

    # Offline fallback
    broken = MagicMock()
    broken.execute.side_effect = RuntimeError("lost connection")
    off = mysql5_service.get_mysql5_metrics(broken)
    assert off.status == "offline"
    assert off.uptime == 0

    # Discovery
    disc_sess = MagicMock()
    disc_sess.execute.return_value.fetchall.return_value = [("ventas", 128.5), ("crm", None)]
    dbs = mysql5_service.list_databases_discovery(disc_sess)
    assert dbs == [{"nombre": "ventas", "tamano_mb": 128.5}, {"nombre": "crm", "tamano_mb": 0.0}]


def test_mysql5_and_mysql8_modular_monitoring(db_session, seed_catalogs):
    _, cred5, inst5 = _seed_instance(db_session, DBMSId.MYSQL5, criticality=4)
    _, cred8, inst8 = _seed_instance(db_session, DBMSId.MYSQL8, criticality=4)

    fake_sess = MagicMock()
    fake_a = MagicMock(status="online", uptime=1000)
    fake_b = MagicMock()
    fake_c = MagicMock()

    with (
        patch.object(mysql5_service, "get_dynamic_session", return_value=fake_sess),
        patch.object(mysql5_service, "get_group_a_connectivity", return_value=fake_a),
        patch.object(mysql5_service, "get_group_b_resources", return_value=fake_b),
        patch.object(mysql5_service, "get_group_c_performance", return_value=fake_c),
    ):
        res5 = mysql5_service.run_mysql5_modular_monitoring(db_session, inst5.id_instancia, cred5.id_credencial)

    assert res5["grupo_a"] is fake_a
    assert res5["grupo_b"] is fake_b
    assert res5["grupo_c"] is fake_c
    assert res5["nivel_criticidad"] == "Crítico"
    fake_sess.close.assert_called_once()

    # MySQL 8 modular
    fake_sess8 = MagicMock()
    with (
        patch.object(mysql8_service, "get_dynamic_session", return_value=fake_sess8),
        patch.object(mysql8_service, "get_group_a_connectivity", return_value=fake_a),
        patch.object(mysql8_service, "get_group_b_resources", return_value=fake_b),
        patch.object(mysql8_service, "get_group_c_performance", return_value=fake_c),
    ):
        res8 = mysql8_service.run_mysql8_modular_monitoring(db_session, inst8.id_instancia, cred8.id_credencial)

    assert res8["grupo_a"] is fake_a
    assert res8["grupo_b"] is fake_b
    assert res8["grupo_c"] is fake_c
    fake_sess8.close.assert_called_once()

    # Missing instance error path
    assert "error" in mysql8_service.run_mysql8_modular_monitoring(db_session, 99999, cred8.id_credencial)


def test_mongodb_metrics_discovery_and_modular(db_session, seed_catalogs):
    mongo = MagicMock()
    mongo.admin.command.return_value = {
        "uptime": 7200,
        "connections": {"current": 12, "available": 88, "totalCreated": 500},
        "opcounters": {"insert": 10, "query": 200, "update": 5, "delete": 1},
        "mem": {"resident": 256, "virtual": 1024},
        "ok": 1.0,
    }
    m = mongodb_service.get_mongodb_metrics(mongo)
    assert m.status == "online"
    assert m.connections_current == 12
    assert m.mem_resident_mb == 256

    # Offline fallback
    broken_mongo = MagicMock()
    broken_mongo.admin.command.side_effect = RuntimeError("timeout")
    assert mongodb_service.get_mongodb_metrics(broken_mongo).status == "offline"

    # Discovery filters out system DBs
    disc_mongo = MagicMock()
    disc_mongo.admin.command.return_value = {
        "databases": [
            {"name": "admin", "sizeOnDisk": 1024 * 1024},
            {"name": "local", "sizeOnDisk": 1024 * 1024},
            {"name": "config", "sizeOnDisk": 1024 * 1024},
            {"name": "analytics", "sizeOnDisk": 10 * 1024 * 1024},
        ]
    }
    assert mongodb_service.list_databases_discovery(disc_mongo) == [{"nombre": "analytics", "tamano_mb": 10.0}]

    # Modular monitoring
    _, cred, inst = _seed_instance(db_session, DBMSId.MONGODB, criticality=4)
    fake_a = MagicMock(status="online", uptime=7200)
    fake_b = MagicMock()
    fake_c = MagicMock()
    with (
        patch.object(mongodb_service, "get_dynamic_session", return_value=mongo),
        patch.object(mongodb_service, "get_group_a_connectivity", return_value=fake_a),
        patch.object(mongodb_service, "get_group_b_resources", return_value=fake_b),
        patch.object(mongodb_service, "get_group_c_performance", return_value=fake_c),
    ):
        res = mongodb_service.run_mongodb_modular_monitoring(db_session, inst.id_instancia, cred.id_credencial)

    assert res["grupo_a"] is fake_a
    assert res["grupo_b"] is fake_b
    assert res["grupo_c"] is fake_c


def test_oracle_modular_monitoring_tcp_path(db_session, seed_catalogs):
    _, cred, inst = _seed_instance(db_session, DBMSId.ORACLE, criticality=4)
    fake_sess = MagicMock()
    fake_a = MagicMock()
    fake_b = MagicMock()
    fake_c = MagicMock()

    with (
        patch.object(oracle_monitoring_service, "get_dynamic_session", return_value=fake_sess),
        patch.object(oracle_monitoring_service, "get_group_a_connectivity", return_value=fake_a),
        patch.object(oracle_monitoring_service, "get_group_b_resources", return_value=fake_b),
        patch.object(oracle_monitoring_service, "get_group_c_performance", return_value=fake_c),
    ):
        res = oracle_monitoring_service.run_oracle_modular_monitoring(
            db_session, inst.id_instancia, cred.id_credencial
        )

    assert res["grupo_a"] is fake_a
    assert res["grupo_b"] is fake_b
    assert res["grupo_c"] is fake_c
    assert res["nivel_criticidad"] == "Crítico"
    fake_sess.close.assert_called_once()

    assert "error" in oracle_monitoring_service.run_oracle_modular_monitoring(
        db_session, 99999, cred.id_credencial
    )
