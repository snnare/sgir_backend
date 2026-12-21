"""Unit tests for SSH injection quoting, Fernet key caching, and SFTP path traversal."""

from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException

from app.core.security.encryption import _derive_fernet, decrypt_password, encrypt_password
from app.services.backups.replication_service import _safe_local_path
from app.services.monitoring.ssh import discovery_provider, metrics_provider


def test_fernet_derivation_is_cached():
    _derive_fernet.cache_clear()
    token = encrypt_password("first-secret")
    assert decrypt_password(token) == "first-secret"
    encrypt_password("second-secret")

    info = _derive_fernet.cache_info()
    assert info.misses == 1
    assert info.hits >= 2


def test_ssh_discovery_quotes_malicious_path_and_extension():
    ssh = MagicMock()
    stdout = MagicMock()
    stdout.read.return_value = b""
    ssh.exec_command.return_value = (MagicMock(), stdout, MagicMock())

    discovery_provider.search_files_modern(ssh, "/var/backups; rm -rf /", ".sql' || id #")
    called_cmd = ssh.exec_command.call_args.args[0]
    assert "'/var/backups; rm -rf /'" in called_cmd
    assert "find '/var/backups; rm -rf /' -name " in called_cmd


def test_ssh_metrics_quotes_malicious_partition_path():
    ssh = MagicMock()
    stdout = MagicMock()
    stdout.read.return_value = b"10.0"
    ssh.exec_command.return_value = (MagicMock(), stdout, MagicMock())

    metrics_provider.get_metrics_modern(ssh, ["/data; whoami"])
    disk_cmds = [call.args[0] for call in ssh.exec_command.call_args_list if "df -h" in call.args[0]]
    assert len(disk_cmds) == 1
    assert "df -h '/data; whoami'" in disk_cmds[0]


def test_safe_local_path_blocks_traversal(tmp_path):
    base = str(tmp_path)
    valid = _safe_local_path(base, "backup_2026.sql.gz")
    assert valid.startswith(base)
    assert valid.endswith("backup_2026.sql.gz")

    for bad_name in ("", "..", ".", "../etc/passwd", "/etc/passwd", "..\\windows\\win.ini"):
        with pytest.raises(HTTPException) as exc_info:
            _safe_local_path(base, bad_name)
        assert exc_info.value.status_code == 400
