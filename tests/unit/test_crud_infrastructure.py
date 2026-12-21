"""Unit & API tests for CMDB infrastructure CRUD endpoints."""

from app.core.security.encryption import decrypt_password
from app.models.infrastructure_models import CredencialAcceso


def test_estados_and_criticidad_catalogs(client, admin_headers):
    estados = client.get("/sgir/v1/crud/estados/", headers=admin_headers)
    assert estados.status_code == 200
    assert len(estados.json()) >= 6

    criticidad = client.get("/sgir/v1/crud/criticidad/", headers=admin_headers)
    assert criticidad.status_code == 200
    assert len(criticidad.json()) == 4


def test_servidor_crud_lifecycle_and_conflict(client, admin_headers):
    payload = {
        "nombre_servidor": "srv-prod-01",
        "direccion_ip": "192.168.10.10",
        "es_legacy": False,
        "descripcion": "Primary DB host",
        "monitoreo_host": True,
        "monitoreo_db": True,
        "id_nivel_criticidad": 4,
        "id_estado_servidor": 1,
    }

    # Create
    created = client.post("/sgir/v1/crud/servidores/", json=payload, headers=admin_headers)
    assert created.status_code == 201
    srv = created.json()
    srv_id = srv["id_servidor"]
    assert srv["direccion_ip"] == "192.168.10.10"

    # Duplicate IP -> 409 Conflict
    dup = client.post("/sgir/v1/crud/servidores/", json=payload, headers=admin_headers)
    assert dup.status_code == 409
    assert dup.json()["error"]["error_code"] == "CONFLICT"

    # Read by ID
    fetched = client.get(f"/sgir/v1/crud/servidores/{srv_id}", headers=admin_headers)
    assert fetched.status_code == 200
    assert fetched.json()["nombre_servidor"] == "srv-prod-01"

    # Update
    updated = client.put(
        f"/sgir/v1/crud/servidores/{srv_id}",
        json={"nombre_servidor": "srv-prod-01-renamed"},
        headers=admin_headers,
    )
    assert updated.status_code == 200
    assert updated.json()["nombre_servidor"] == "srv-prod-01-renamed"

    # Delete
    deleted = client.delete(f"/sgir/v1/crud/servidores/{srv_id}", headers=admin_headers)
    assert deleted.status_code == 204

    # Reading deleted -> 404 Not Found
    missing = client.get(f"/sgir/v1/crud/servidores/{srv_id}", headers=admin_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["error_code"] == "NOT_FOUND"


def test_credencial_password_is_encrypted_at_rest_and_hidden_in_response(client, db_session, admin_headers):
    srv_res = client.post(
        "/sgir/v1/crud/servidores/",
        json={
            "nombre_servidor": "srv-ssh-01",
            "direccion_ip": "10.20.30.40",
            "es_legacy": False,
            "id_nivel_criticidad": 3,
            "id_estado_servidor": 1,
        },
        headers=admin_headers,
    )
    srv_id = srv_res.json()["id_servidor"]

    raw_secret = "SshRootPassword!99"
    cred_res = client.post(
        "/sgir/v1/crud/credenciales/",
        json={
            "usuario": "monitor_ssh",
            "password": raw_secret,
            "id_tipo_acceso": 1,
            "id_estado_credencial": 1,
            "id_servidor": srv_id,
        },
        headers=admin_headers,
    )
    assert cred_res.status_code == 201
    body = cred_res.json()
    assert body["usuario"] == "monitor_ssh"
    assert "password" not in body
    assert "password_hash" not in body

    # Verify DB stores encrypted ciphertext that decrypts back to original secret
    db_cred = db_session.query(CredencialAcceso).filter_by(id_credencial=body["id_credencial"]).first()
    assert db_cred is not None
    assert db_cred.password_hash != raw_secret
    assert decrypt_password(db_cred.password_hash) == raw_secret


def test_validation_error_format(client, admin_headers):
    # Missing required fields should trigger custom RequestValidationError handler
    res = client.post("/sgir/v1/crud/servidores/", json={"nombre_servidor": "incomplete"}, headers=admin_headers)
    assert res.status_code == 422
    body = res.json()
    assert body["success"] is False
    assert body["error"]["error_code"] == "VALIDATION_ERROR"
    assert "missing_fields" in body["error"]["detail"]
