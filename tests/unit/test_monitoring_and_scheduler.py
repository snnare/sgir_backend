"""Unit & API tests for SSH monitoring providers, alerting, and scheduler controls."""

from decimal import Decimal
from unittest.mock import patch

from app.core.security.encryption import encrypt_password
from app.models.infrastructure_models import CredencialAcceso, Servidor
from app.models.monitoring_persistence_models import Alerta, Metrica, Monitoreo
from app.services.monitoring.ssh import discovery_provider, metrics_provider
from app.services.monitoring.ssh_service import LIVE_METRICS_CACHE, get_server_health_status, run_ssh_monitoring


def test_metrics_provider_modern_parsing(mock_ssh_client):
    ssh = mock_ssh_client(
        {
            "top -bn1": "23.5",
            "free | grep Mem": "64.25",
            "df -h /": "72",
            "/proc/uptime": "12.5",
        }
    )
    metrics = metrics_provider.get_metrics_modern(ssh, ["/"])
    assert metrics["CPU_Usage"] == Decimal("23.5")
    assert metrics["RAM_Usage"] == Decimal("64.25")
    assert metrics["Disk_Usage(/)"] == Decimal("72.0")
    assert metrics["Uptime"] == Decimal("12.5")


def test_metrics_provider_legacy_parsing(mock_ssh_client):
    ssh = mock_ssh_client(
        {
            "top -bn1": "15.2",
            "free -m": "51.0",
            "df -h /var": "88",
            "/proc/uptime": "45.75",
        }
    )
    metrics = metrics_provider.get_metrics_legacy(ssh, ["/var"])
    assert metrics["CPU_Usage"] == Decimal("15.2")
    assert metrics["RAM_Usage"] == Decimal("51.0")
    assert metrics["Disk_Usage(/var)"] == Decimal("88.0")
    assert metrics["Uptime"] == Decimal("45.75")


def test_discovery_provider_filesystems_and_cron(mock_ssh_client):
    df_output = (
        "Filesystem      Size  Used Avail Use% Mounted on\n"
        "tmpfs           1.0G  0.0G  1.0G   0% /run\n"
        "/dev/sda1        50G   20G   30G  40% /\n"
        "/dev/sdb1       200G  150G   50G  75% /data\n"
    )
    cron_output = (
        "# comment line\n"
        "PATH=/usr/bin\n"
        "0 2 * * * /usr/local/bin/backup.sh\n"
        "@daily /opt/scripts/cleanup.sh\n"
    )
    ssh = mock_ssh_client({"df -h": df_output, "crontab -l": cron_output})

    fs = discovery_provider.discover_filesystems(ssh)
    assert len(fs) == 2
    assert fs[0]["mount_point"] == "/"
    assert fs[1]["mount_point"] == "/data"

    crons = discovery_provider.discover_cron_tasks(ssh)
    assert len(crons) == 2
    assert crons[0]["schedule"] == "0 2 * * *"
    assert crons[1]["schedule"] == "@daily"


def test_run_ssh_monitoring_triggers_alerts_and_updates_live_cache(db_session, seed_catalogs, mock_ssh_client):
    srv = Servidor(
        nombre_servidor="srv-hot-01",
        direccion_ip="10.0.1.50",
        es_legacy=False,
        monitoreo_host=True,
        id_nivel_criticidad=4,
        id_estado_servidor=1,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    cred = CredencialAcceso(
        usuario="mon",
        password_hash=encrypt_password("secret"),
        id_tipo_acceso=1,
        id_estado_credencial=1,
        id_servidor=srv.id_servidor,
    )
    db_session.add(cred)
    db_session.commit()
    db_session.refresh(cred)

    # Simulate high CPU (95%) and high Disk (91%) to trigger both hardware & disk alerts
    ssh = mock_ssh_client(
        {
            "top -bn1": "95.0",
            "free | grep Mem": "50.0",
            "df -h /": "91",
            "/proc/uptime": "10.0",
        }
    )

    LIVE_METRICS_CACHE.pop(srv.id_servidor, None)
    with patch("app.services.monitoring.ssh_service.get_ssh_connection", return_value=ssh):
        result = run_ssh_monitoring(db_session, srv.id_servidor, cred.id_credencial)

    assert result["alerta"] is True
    assert srv.id_servidor in LIVE_METRICS_CACHE
    assert LIVE_METRICS_CACHE[srv.id_servidor].startswith("95.0|50.0|/:91.0|10.0|")

    # Verify DB persistence: 1 successful Monitoreo, 2 threshold Metricas, 2 Alertas (disk + hw)
    mon = db_session.query(Monitoreo).filter_by(id_monitoreo=result["monitoreo_id"]).first()
    assert mon is not None
    assert mon.id_estado_monitoreo == 4

    metricas = db_session.query(Metrica).filter_by(id_monitoreo=mon.id_monitoreo).all()
    assert len(metricas) == 2

    alertas = db_session.query(Alerta).filter_by(id_servidor=srv.id_servidor).all()
    assert len(alertas) == 2

    # Health status should report critical because threshold metrics exist on last session
    health = get_server_health_status(db_session, srv.id_servidor)
    assert health["status"] == "critical"
    assert health["live_metrics"]["cpu"] == 95.0


def test_scheduler_rbac_and_controls(client, admin_headers, user_headers):
    # Regular user can read status, but cannot pause/resume
    status_res = client.get("/sgir/v1/m1/host/scheduler/status", headers=user_headers)
    assert status_res.status_code == 200
    assert status_res.json()["status"] in {"paused", "running", "stopped"}

    forbidden_pause = client.post("/sgir/v1/m1/host/scheduler/pause", headers=user_headers)
    assert forbidden_pause.status_code == 403

    forbidden_resume = client.post("/sgir/v1/m1/host/scheduler/resume", headers=user_headers)
    assert forbidden_resume.status_code == 403

    # Admin can resume and pause
    resume_res = client.post("/sgir/v1/m1/host/scheduler/resume", headers=admin_headers)
    assert resume_res.status_code == 200
    assert resume_res.json()["status"] == "running"

    pause_res = client.post("/sgir/v1/m1/host/scheduler/pause", headers=admin_headers)
    assert pause_res.status_code == 200
    assert pause_res.json()["status"] == "paused"
