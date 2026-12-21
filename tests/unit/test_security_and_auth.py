"""Unit & API tests for security primitives and authentication endpoints."""

from datetime import timedelta

from app.core.security.encryption import decrypt_password, encrypt_password
from app.core.security.hashing import get_password_hash, verify_password
from app.core.security.tokens import create_access_token


def test_password_hashing_roundtrip():
    raw = "SuperSecret#2026"
    hashed = get_password_hash(raw)
    assert hashed != raw
    assert verify_password(raw, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_fernet_encryption_roundtrip():
    secret = "db_remote_p@ssw0rd!"
    token = encrypt_password(secret)
    assert token != secret
    assert decrypt_password(token) == secret


def test_register_login_me_and_logout_flow(client):
    # 1. Register user
    payload = {
        "nombres": "Jane",
        "apellidos": "Doe",
        "email": "jane.doe@sgir.example.com",
        "password": "StrongPassword123!",
        "id_rol": 2,
        "id_estado_usuario": 1,
    }
    reg = client.post("/sgir/v1/crud/users/", json=payload)
    assert reg.status_code == 201
    user_data = reg.json()
    assert user_data["email"] == payload["email"]
    assert "password" not in user_data
    assert "password_hash" not in user_data

    # 2. Duplicate registration returns 400
    dup = client.post("/sgir/v1/crud/users/", json=payload)
    assert dup.status_code == 400

    # 3. Login with form data
    login = client.post(
        "/sgir/v1/crud/users/login",
        data={"username": payload["email"], "password": payload["password"]},
    )
    assert login.status_code == 200
    token_data = login.json()
    assert token_data["token_type"] == "bearer"
    assert "access_token" in token_data

    headers = {"Authorization": f"Bearer {token_data['access_token']}"}

    # 4. /me returns authenticated user
    me = client.get("/sgir/v1/crud/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == payload["email"]

    # 5. Logout succeeds
    logout = client.post("/sgir/v1/crud/users/logout", headers=headers)
    assert logout.status_code == 200


def test_login_invalid_credentials(client, admin_user):
    res = client.post(
        "/sgir/v1/crud/users/login",
        data={"username": admin_user.email, "password": "wrong-password"},
    )
    assert res.status_code == 401
    body = res.json()
    assert body["success"] is False
    assert body["error"]["error_code"] == "AUTHENTICATION_ERROR"


def test_protected_endpoint_rejects_missing_or_expired_token(client, admin_user):
    # No token
    res_no_token = client.get("/sgir/v1/crud/servidores/")
    assert res_no_token.status_code == 401

    # Expired token
    expired_token = create_access_token(
        data={"sub": admin_user.email},
        expires_delta=timedelta(minutes=-5),
    )
    res_expired = client.get(
        "/sgir/v1/crud/servidores/",
        headers={"Authorization": f"Bearer {expired_token}"},
    )
    assert res_expired.status_code == 401

    # Malformed token
    res_invalid = client.get(
        "/sgir/v1/crud/servidores/",
        headers={"Authorization": "Bearer not-a-valid-jwt"},
    )
    assert res_invalid.status_code == 401


def test_public_registration_cannot_escalate_to_admin(client):
    payload = {
        "nombres": "Attacker",
        "apellidos": "Test",
        "email": "attacker@sgir.example.com",
        "password": "StrongPassword123!",
        "id_rol": 1,  # Attempt to self-assign Admin
        "id_estado_usuario": 1,
    }
    res = client.post("/sgir/v1/crud/users/", json=payload)
    assert res.status_code == 201
    assert res.json()["id_rol"] == 2  # Forced to non-privileged Operador role


def test_user_rbac_self_vs_admin(client, admin_user, regular_user, admin_headers, user_headers):
    # Regular user cannot list all users or access/delete admin account
    assert client.get("/sgir/v1/crud/users/", headers=user_headers).status_code == 403
    assert client.get(f"/sgir/v1/crud/users/{admin_user.id_usuario}", headers=user_headers).status_code == 403
    assert client.delete(f"/sgir/v1/crud/users/{admin_user.id_usuario}", headers=user_headers).status_code == 403

    # Regular user CAN read their own account
    own = client.get(f"/sgir/v1/crud/users/{regular_user.id_usuario}", headers=user_headers)
    assert own.status_code == 200
    assert own.json()["email"] == regular_user.email

    # Admin CAN list users and delete regular_user
    listing = client.get("/sgir/v1/crud/users/", headers=admin_headers)
    assert listing.status_code == 200
    assert len(listing.json()) >= 2

    deleted = client.delete(f"/sgir/v1/crud/users/{regular_user.id_usuario}", headers=admin_headers)
    assert deleted.status_code == 204

