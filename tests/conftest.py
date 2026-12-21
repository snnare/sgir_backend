"""Shared pytest fixtures for fast, isolated unit and API tests.

Uses an in-memory SQLite database with SQLAlchemy compiler adapters for
PostgreSQL-specific column types (JSONB, BigInteger autoincrement) so the full
ORM schema and FastAPI TestClient run cleanly without Docker or external DBs.
"""

from collections.abc import Generator
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool


# Register SQLite compilation adapters for Postgres-only types used in ORM models
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(element, compiler, **kw):
    return "JSON"


@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(element, compiler, **kw):
    # SQLite only auto-increments INTEGER PRIMARY KEY (not BIGINT)
    return "INTEGER"


# Import all models so Base.metadata knows every table before create_all()
from app.core.security.hashing import get_password_hash  # noqa: E402
from app.core.security.tokens import create_access_token  # noqa: E402
from app.db.postgres.postgres_connection import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402, F401
    audit_model,
    backup_models,
    infrastructure_models,
    monitoring_persistence_models,
    user_models,
)
from app.models.audit_model import TipoEventoAuditoria  # noqa: E402
from app.models.backup_models import TipoAlmacenamiento, TipoRespaldo  # noqa: E402
from app.models.infrastructure_models import DBMS, NivelCriticidad, TipoAcceso  # noqa: E402
from app.models.monitoring_persistence_models import NivelAlerta  # noqa: E402
from app.models.user_models import Role, User, UserStatus  # noqa: E402


@pytest.fixture()
def db_engine():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture()
def db_session(db_engine) -> Generator[Session, None, None]:
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=db_engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def seed_catalogs(db_session: Session) -> dict:
    """Seeds the baseline catalog rows required by FK constraints across modules."""
    roles = [
        Role(id_rol=1, nombre_rol="Administrador"),
        Role(id_rol=2, nombre_rol="Operador"),
    ]
    estados = [
        UserStatus(id_estado=1, nombre_estado="Activo"),
        UserStatus(id_estado=2, nombre_estado="Inactivo"),
        UserStatus(id_estado=3, nombre_estado="Pendiente"),
        UserStatus(id_estado=4, nombre_estado="Exitoso"),
        UserStatus(id_estado=5, nombre_estado="Fallido"),
        UserStatus(id_estado=6, nombre_estado="Abierta"),
    ]
    eventos = [
        TipoEventoAuditoria(id_tipo_evento=1, nombre_evento="Consulta"),
        TipoEventoAuditoria(id_tipo_evento=2, nombre_evento="Creación"),
        TipoEventoAuditoria(id_tipo_evento=3, nombre_evento="Modificación"),
        TipoEventoAuditoria(id_tipo_evento=4, nombre_evento="Eliminación"),
        TipoEventoAuditoria(id_tipo_evento=5, nombre_evento="Ejecución"),
        TipoEventoAuditoria(id_tipo_evento=6, nombre_evento="Descubrimiento"),
    ]
    criticidades = [
        NivelCriticidad(id_nivel_criticidad=1, nombre_nivel="Bajo"),
        NivelCriticidad(id_nivel_criticidad=2, nombre_nivel="Medio"),
        NivelCriticidad(id_nivel_criticidad=3, nombre_nivel="Alto"),
        NivelCriticidad(id_nivel_criticidad=4, nombre_nivel="Crítico"),
    ]
    tipos_acceso = [
        TipoAcceso(id_tipo_acceso=1, nombre_tipo="SSH"),
        TipoAcceso(id_tipo_acceso=2, nombre_tipo="DB Native"),
    ]
    dbms_list = [
        DBMS(id_dbms=1, nombre_dbms="PostgreSQL", version="16.2"),
        DBMS(id_dbms=2, nombre_dbms="MySQL", version="5.7.44"),
        DBMS(id_dbms=3, nombre_dbms="MySQL", version="8.0.36"),
        DBMS(id_dbms=4, nombre_dbms="Oracle Database", version="19c"),
        DBMS(id_dbms=5, nombre_dbms="MongoDB", version="8.0"),
    ]
    niveles_alerta = [
        NivelAlerta(id_nivel_alerta=1, nombre_nivel="Info"),
        NivelAlerta(id_nivel_alerta=2, nombre_nivel="Advertencia"),
        NivelAlerta(id_nivel_alerta=3, nombre_nivel="Crítico"),
        NivelAlerta(id_nivel_alerta=4, nombre_nivel="Fatal"),
    ]
    tipos_respaldo = [
        TipoRespaldo(id_tipo_respaldo=1, nombre_tipo="Completo"),
    ]
    tipos_almacenamiento = [
        TipoAlmacenamiento(id_tipo_almacenamiento=1, nombre_tipo="Local"),
    ]

    db_session.add_all(
        roles
        + estados
        + eventos
        + criticidades
        + tipos_acceso
        + dbms_list
        + niveles_alerta
        + tipos_respaldo
        + tipos_almacenamiento
    )
    db_session.commit()
    return {"seeded": True}


@pytest.fixture()
def admin_user(db_session: Session, seed_catalogs) -> User:
    user = User(
        nombres="Admin",
        apellidos="Tester",
        email="admin@sgir.example.com",
        password_hash=get_password_hash("AdminPass123!"),
        id_rol=1,
        id_estado_usuario=1,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def regular_user(db_session: Session, seed_catalogs) -> User:
    user = User(
        nombres="Operator",
        apellidos="Tester",
        email="operator@sgir.example.com",
        password_hash=get_password_hash("OperatorPass123!"),
        id_rol=2,
        id_estado_usuario=1,
    )
    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)
    return user


@pytest.fixture()
def admin_headers(admin_user: User) -> dict[str, str]:
    token = create_access_token(data={"sub": admin_user.email})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def user_headers(regular_user: User) -> dict[str, str]:
    token = create_access_token(data={"sub": regular_user.email})
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(autouse=True)
def _reset_security_state():
    """Resets in-memory rate limiters and revoked JWT denylist between tests."""
    from app.core.security.tokens import clear_revoked_tokens
    from app.routes.core_crud.security.user_routes import login_rate_limiter, register_rate_limiter

    clear_revoked_tokens()
    login_rate_limiter.reset()
    register_rate_limiter.reset()
    yield
    clear_revoked_tokens()
    login_rate_limiter.reset()
    register_rate_limiter.reset()


@pytest.fixture()
def client(db_session: Session, seed_catalogs) -> Generator[TestClient, None, None]:
    """FastAPI TestClient backed by the isolated in-memory SQLite session."""

    def _override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def mock_ssh_client():
    """Factory fixture that builds a mocked Paramiko SSHClient with scripted stdout per command."""

    def _build(command_outputs: dict[str, str]):
        ssh = MagicMock()

        def _exec_command(cmd: str, *args, **kwargs):
            stdout = MagicMock()
            stderr = MagicMock()
            stdin = MagicMock()
            matched = ""
            for key, value in command_outputs.items():
                if key in cmd:
                    matched = value
                    break
            stdout.read.return_value = matched.encode("utf-8")
            stderr.read.return_value = b""
            return stdin, stdout, stderr

        ssh.exec_command.side_effect = _exec_command
        return ssh

    return _build
