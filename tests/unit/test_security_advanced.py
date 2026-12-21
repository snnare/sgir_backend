"""Unit & API tests for JWT revocation, auth rate limiting, and SSH host key policies."""

from unittest.mock import MagicMock, patch

import paramiko
import pytest
from fastapi import HTTPException

from app.core.security.rate_limit import RateLimiter
from app.core.ssh_orchestrator import _apply_host_key_policy


def test_logout_revokes_jwt_token(client, admin_user):
    login = client.post(
        "/sgir/v1/crud/users/login",
        data={"username": admin_user.email, "password": "AdminPass123!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Token works before logout
    assert client.get("/sgir/v1/crud/users/me", headers=headers).status_code == 200

    # Logout revokes token
    assert client.post("/sgir/v1/crud/users/logout", headers=headers).status_code == 200

    # Same token is now rejected with 401
    assert client.get("/sgir/v1/crud/users/me", headers=headers).status_code == 401


def test_rate_limiter_enforces_limit_per_ip():
    limiter = RateLimiter(max_requests=2, window_seconds=60)
    req = MagicMock()
    req.client.host = "203.0.113.10"

    limiter(req)
    limiter(req)

    with pytest.raises(HTTPException) as exc_info:
        limiter(req)
    assert exc_info.value.status_code == 429

    # Different IP is unaffected
    other_req = MagicMock()
    other_req.client.host = "203.0.113.11"
    limiter(other_req)


def test_ssh_host_key_policy_modes():
    for mode, expected_cls in (
        ("reject", paramiko.RejectPolicy),
        ("warning", paramiko.WarningPolicy),
        ("auto", paramiko.AutoAddPolicy),
    ):
        client = MagicMock()
        with patch("app.core.ssh_orchestrator.settings") as mock_settings:
            mock_settings.SSH_HOST_KEY_POLICY = mode
            mock_settings.SSH_KNOWN_HOSTS_PATH = None
            _apply_host_key_policy(client)

        policy_arg = client.set_missing_host_key_policy.call_args.args[0]
        assert isinstance(policy_arg, expected_cls)
