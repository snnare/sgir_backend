import logging
import threading
import time

import paramiko
from fastapi import HTTPException

from app.core.config_core import settings
from app.core.enums import TipoAcceso
from app.core.security.encryption import decrypt_password
from app.models.infrastructure_models import CredencialAcceso, Servidor

logger = logging.getLogger("ssh_orchestrator")

# POOL GLOBAL THREAD-SAFE DE CONEXIONES SSH: { servidor_id: paramiko.SSHClient }
SSH_POOL: dict[int, paramiko.SSHClient] = {}
_SSH_POOL_LOCK = threading.Lock()


def _apply_host_key_policy(client: paramiko.SSHClient) -> None:
    """Configura la política de verificación de host keys según Settings."""
    if settings.SSH_KNOWN_HOSTS_PATH:
        client.load_host_keys(settings.SSH_KNOWN_HOSTS_PATH)
    else:
        client.load_system_host_keys()

    policy = settings.SSH_HOST_KEY_POLICY.lower()
    if policy == "reject":
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    elif policy == "warning":
        client.set_missing_host_key_policy(paramiko.WarningPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())


def ssh_no_legacy(host: str, port: int, user: str, password: str) -> paramiko.SSHClient:
    """Perfil de conexión estándar para sistemas modernos con Keep-Alive."""
    client = paramiko.SSHClient()
    _apply_host_key_policy(client)
    client.connect(
        hostname=host,
        port=port,
        username=user,
        password=password,
        timeout=10,
    )
    transport = client.get_transport()
    if transport:
        transport.set_keepalive(30)
    return client


def ssh_legacy(host: str, port: int, user: str, password: str) -> paramiko.SSHClient:
    """Perfil de conexión para sistemas antiguos (RHEL 4/5)."""
    client = paramiko.SSHClient()
    _apply_host_key_policy(client)
    client.connect(
        hostname=host,
        port=port,
        username=user,
        password=password,
        timeout=15,
        banner_timeout=30,
        allow_agent=False,
        look_for_keys=False,
        disabled_algorithms={"pubkeys": ["rsa-sha2-256", "rsa-sha2-512"]},
    )
    transport = client.get_transport()
    if transport:
        transport.set_keepalive(30)
    return client


def is_connection_alive(client: paramiko.SSHClient | None) -> bool:
    """Verifica si la conexión sigue activa intentando un comando nulo."""
    if client is None or client.get_transport() is None or not client.get_transport().is_active():
        return False
    try:
        client.exec_command("ls -d .", timeout=5)
        return True
    except Exception:
        return False


def get_ssh_connection(
    servidor: Servidor,
    credencial: CredencialAcceso,
    use_pool: bool = True,
) -> paramiko.SSHClient:
    """
    ORQUESTADOR DE CONEXIÓN SSH CON POOLING THREAD-SAFE:
    1. Reutiliza conexiones existentes si están activas.
    2. Gestiona reintentos y perfiles legacy.
    """
    # 1. Verificar Pool (bajo lock)
    if use_pool:
        with _SSH_POOL_LOCK:
            existing_client = SSH_POOL.get(servidor.id_servidor)
        if existing_client is not None:
            if is_connection_alive(existing_client):
                logger.debug("Reutilizando conexión SSH activa para %s", servidor.direccion_ip)
                return existing_client
            logger.info("Conexión SSH muerta para %s, reconectando...", servidor.direccion_ip)
            with _SSH_POOL_LOCK:
                if SSH_POOL.get(servidor.id_servidor) is existing_client:
                    del SSH_POOL[servidor.id_servidor]
            try:
                existing_client.close()
            except Exception:
                pass

    # 2. Validación de Tipo
    if credencial.id_tipo_acceso != TipoAcceso.SSH:
        raise HTTPException(
            status_code=400,
            detail=f"Error: La credencial '{credencial.usuario}' no es de tipo SSH.",
        )

    password = decrypt_password(credencial.password_hash)
    host_raw = servidor.direccion_ip
    user = credencial.usuario

    if ":" in host_raw:
        host, port_str = host_raw.split(":", 1)
        port = int(port_str)
    else:
        host = host_raw
        port = 22

    max_intentos = 3
    for intento in range(1, max_intentos + 1):
        try:
            logger.info(
                "SSH Handshake %d/%d para %s:%d (Legacy: %s)",
                intento,
                max_intentos,
                host,
                port,
                servidor.es_legacy,
            )
            client = (
                ssh_legacy(host, port, user, password)
                if servidor.es_legacy
                else ssh_no_legacy(host, port, user, password)
            )
            if use_pool:
                with _SSH_POOL_LOCK:
                    old_client = SSH_POOL.get(servidor.id_servidor)
                    SSH_POOL[servidor.id_servidor] = client
                if old_client is not None and old_client is not client:
                    try:
                        old_client.close()
                    except Exception:
                        pass
            return client
        except Exception as e:
            logger.warning("Fallo en handshake SSH %d para %s: %s", intento, host, e)
            if intento < max_intentos:
                time.sleep(2)

    raise HTTPException(
        status_code=500,
        detail=f"Fallo de conexión SSH con {servidor.direccion_ip} tras {max_intentos} intentos.",
    )


def close_all_ssh_connections() -> None:
    """Libera todas las conexiones del pool (Uso en apagado del sistema)."""
    with _SSH_POOL_LOCK:
        items = list(SSH_POOL.items())
        SSH_POOL.clear()

    for srv_id, client in items:
        try:
            client.close()
            logger.info("Conexión SSH %s cerrada.", srv_id)
        except Exception:
            pass
