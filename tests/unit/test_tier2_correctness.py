"""Unit & API tests for Tier 2 correctness, concurrency, enums, and scheduler safety."""

from unittest.mock import MagicMock, patch

from app.core.enums import EstadoGeneral, NivelAlerta, TipoAcceso
from app.core.scheduler_manager import scheduler
from app.core.security.encryption import encrypt_password
from app.core.ssh_orchestrator import SSH_POOL, close_all_ssh_connections, get_ssh_connection
from app.models.infrastructure_models import CredencialAcceso, Servidor
from app.models.monitoring_persistence_models import Alerta


def test_ssh_connectivity_endpoint_uses_non_pooled_connection(client, db_session, admin_headers):
    srv = Servidor(
        nombre_servidor="srv-pool-check",
        direccion_ip="10.99.0.10",
        es_legacy=False,
        id_nivel_criticidad=2,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    cred = CredencialAcceso(
        usuario="ops",
        password_hash=encrypt_password("pass123"),
        id_tipo_acceso=TipoAcceso.SSH,
        id_estado_credencial=EstadoGeneral.ACTIVO,
        id_servidor=srv.id_servidor,
    )
    db_session.add(cred)
    db_session.commit()
    db_session.refresh(cred)

    ephemeral_ssh = MagicMock()
    stdout = MagicMock()
    stdout.read.return_value = b"ops\nup 5 days\n"
    ephemeral_ssh.exec_command.return_value = (MagicMock(), stdout, MagicMock())

    with patch(
        "app.routes.core_crud.infrastructure.credencial_acceso_routes.get_ssh_connection",
        return_value=ephemeral_ssh,
    ) as mock_get_ssh:
        res = client.post(
            f"/sgir/v1/crud/credenciales/test-ssh/{srv.id_servidor}/{cred.id_credencial}",
            headers=admin_headers,
        )

    assert res.status_code == 200
    assert mock_get_ssh.call_args.kwargs.get("use_pool") is False
    ephemeral_ssh.close.assert_called_once()


def test_ssh_pool_reuses_and_closes_connections_cleanly():
    close_all_ssh_connections()
    srv = Servidor(id_servidor=999, nombre_servidor="s", direccion_ip="10.0.0.5", es_legacy=False)
    cred = CredencialAcceso(
        usuario="mon",
        password_hash=encrypt_password("pw"),
        id_tipo_acceso=TipoAcceso.SSH,
    )

    fake_client = MagicMock()
    fake_client.get_transport.return_value.is_active.return_value = True

    with patch("app.core.ssh_orchestrator.ssh_no_legacy", return_value=fake_client) as mock_connect:
        c1 = get_ssh_connection(srv, cred, use_pool=True)
        c2 = get_ssh_connection(srv, cred, use_pool=True)

    assert c1 is fake_client
    assert c2 is fake_client
    mock_connect.assert_called_once()
    assert 999 in SSH_POOL

    close_all_ssh_connections()
    fake_client.close.assert_called_once()
    assert 999 not in SSH_POOL


def test_sre_offline_report_counts_open_alerts_status_6(client, db_session, admin_headers):
    srv = Servidor(
        nombre_servidor="srv-alerts",
        direccion_ip="10.50.0.1",
        es_legacy=False,
        id_nivel_criticidad=4,
        id_estado_servidor=EstadoGeneral.ACTIVO,
    )
    db_session.add(srv)
    db_session.commit()
    db_session.refresh(srv)

    # 2 open alerts (status 6 = ABIERTA) and 1 closed alert (status 7 = CERRADA)
    db_session.add_all(
        [
            Alerta(
                descripcion="CPU alta",
                id_servidor=srv.id_servidor,
                id_nivel_alerta=NivelAlerta.CRITICO,
                id_estado_alerta=EstadoGeneral.ABIERTA,
            ),
            Alerta(
                descripcion="Disco alto",
                id_servidor=srv.id_servidor,
                id_nivel_alerta=NivelAlerta.ADVERTENCIA,
                id_estado_alerta=EstadoGeneral.ABIERTA,
            ),
            Alerta(
                descripcion="Resuelta",
                id_servidor=srv.id_servidor,
                id_nivel_alerta=NivelAlerta.INFORMATIVO,
                id_estado_alerta=EstadoGeneral.CERRADA,
            ),
        ]
    )
    db_session.commit()

    with patch("app.services.reports.pdf_service.generate_general_sre_pdf", return_value=b"%PDF-1.4") as mock_pdf:
        res = client.get("/sgir/v1/assets/sre-pdf-offline", headers=admin_headers)

    assert res.status_code == 200
    assert mock_pdf.call_args.kwargs["total_alerts"] == 2


def test_scheduler_jobs_have_overlap_protection(client):
    jobs = scheduler.get_jobs()
    assert len(jobs) >= 6
    for job in jobs:
        assert job.max_instances == 1
        assert job.coalesce is True
