# SGIR Backend — Infrastructure & Backup Management System

> 🌐 **Language:** [Español](README.md) | **English**

**SGIR Backend** is a REST API built with **FastAPI**, **SQLAlchemy 2**, **Alembic**, and **PostgreSQL 16** for SRE infrastructure observability, CMDB asset inventory, agentless multi-engine monitoring (SSH, MySQL 5/8, Oracle 10g–21c, MongoDB), and backup lifecycle management with PDF/CSV reporting.

---

## Architecture & Modules

Endpoints are organized by domain under the `/sgir/v1/` prefix:

| Prefix | Module | Responsibility |
| :--- | :--- | :--- |
| `/sgir/v1/crud` | **CMDB, Security & Catalogs** | CRUD for users (RBAC), roles, servers, partitions, encrypted credentials (Fernet), DB instances, databases, backup policies, backups, alerts, and audit logs |
| `/sgir/v1/m1` | **Active Monitoring (SRE)** | Agentless SSH host monitoring (modern & legacy RHEL 4/5), criticality-based modular monitoring for MySQL 5/8, Oracle & MongoDB, in-memory live caches (`LIVE_METRICS_CACHE`, `LIVE_DB_CACHE`), scheduler control, and health checks |
| `/sgir/v1/m2` | **Asset Discovery** | Parallel database auto-discovery, remote filesystem discovery (`df -h`), and `crontab` inspection |
| `/sgir/v1/m3` | **Backup Management** | Remote SSH dump discovery (`.sql`, `.dmp`, `.archive`, `.gz`), SFTP download/bridge replication with SHA-256/MD5 integrity verification, and automated retention policies |
| `/sgir/v1/assets` & `/sgir/v1/backups` | **Reports (Authenticated)** | Online and offline A4 PDF reports (WeasyPrint + Jinja2) and Excel-ready CSV exports (UTF-8 BOM) for CMDB inventory, SRE health, monthly SLA, and backup history |

---

## Tech Stack

* **Runtime & Package Manager:** Python 3.14+ with [`uv`](https://docs.astral.sh/uv/)
* **API & Validation:** FastAPI, Pydantic v2 (`ConfigDict`), `pydantic-settings`
* **Database & Migrations:** PostgreSQL 16, SQLAlchemy 2.0 (tuned connection pool + `pool_pre_ping`), Alembic
* **Remote Monitoring:** Paramiko (thread-safe SSH pool with Keep-Alive), PyMySQL, `oracledb`, PyMongo, `icmplib`
* **Background Jobs:** APScheduler (`AsyncIOScheduler` + `ThreadPoolExecutor` with `max_instances=1` and `coalesce=True`)
* **Security:** JWT (`python-jose`), Bcrypt (`bcrypt`), cached Fernet encryption (`cryptography`), role-based access control (`app/core/enums.py`), `shlex.quote()` SSH command escaping, and SFTP path-traversal protection
* **Reporting:** WeasyPrint + Jinja2
* **Containers & Quality:** Podman / Docker (multi-stage + `.dockerignore`), `pytest`, `pytest-cov`, `ruff`

---

## Quick Start (Local Development)

### 1. Configure environment variables
```bash
cp .env.example .env
# Edit .env with your database credentials and a strong SECRET_KEY
```

### 2. Install dependencies with `uv`
```bash
uv sync
```

### 3. Start PostgreSQL (Podman or Docker)
From the companion `SGIR/bd` repository:
```bash
cd ../SGIR/bd
cp .env.example .env
podman compose up -d db
```

### 4. Apply Alembic migrations and start the API
```bash
cd ../sgir_backend
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Interactive OpenAPI docs will be available at `http://localhost:8000/docs`.

---

## Container Deployment (Podman / Docker)

Build the image directly:
```bash
podman build -t localhost/sgir-backend:latest .
```

Or rebuild and recreate the running container from `SGIR/bd`:
```bash
cd ../SGIR/bd
podman compose up -d --build --force-recreate backend
```

> **Podman + SELinux (`Enforcing`) note:** volume mounts in `SGIR/bd/docker-compose*.yml` already include `:Z`/`:z` labels and non-privileged host ports (`>= 1024`).

---

## Database Migrations (Alembic)

Alembic automatically reads `POSTGRES_DATABASE_URL` from `app/core/config_core.py` and imports all ORM models from `app/models/`:

```bash
# Check current revision
uv run alembic current

# Generate a new migration after editing ORM models
uv run alembic revision --autogenerate -m "describe your change"

# Apply pending migrations
uv run alembic upgrade head
```

---

## Testing & Code Quality

### Isolated Unit & API Tests (no Docker/Podman required)
Powered by FastAPI `TestClient`, an in-memory SQLite database (with PostgreSQL `JSONB`/`BigInteger` compiler adapters), and mocked Paramiko/WeasyPrint layers:

```bash
# Run the full isolated test suite
uv run pytest

# Run with coverage report
uv run pytest --cov=app --cov-report=term-missing

# Lint with Ruff
uv run ruff check tests/
```

### Live Integration Tests (requires running containers)
Suites under `tests/00_base.py`, `tests/01_basic_test_api.py`, `tests/crud/`, `tests/m1/`, `tests/m3/`, and `tests/reports/` send live HTTP requests to `http://localhost:8000`:

```bash
uv run python -m unittest tests/00_base.py tests/01_basic_test_api.py -v
```

---

## Project Layout

```text
sgir_backend/
├── alembic/                 # Versioned PostgreSQL migrations
├── alembic.ini
├── app/
│   ├── core/                # Settings, IntEnums, RBAC deps, DB/SSH pools, scheduler, security
│   ├── db/postgres/         # Core PostgreSQL engine & session dependency
│   ├── models/              # SQLAlchemy 2 ORM models
│   ├── routes/
│   │   ├── core_crud/       # CRUD routes (security, audit, catalogs, infrastructure, backups)
│   │   ├── healths/         # Health checks (PostgreSQL & ICMP ping)
│   │   ├── monitoring/      # M1 (hosts & DBs), M2 (discovery), M3 (backups)
│   │   └── reports/         # PDF & CSV reports (assets, SRE, SLA, backups)
│   ├── schemas/             # Pydantic v2 schemas (ConfigDict)
│   ├── services/            # Business logic, SSH/DB collectors, replication, retention & PDFs
│   ├── templates/reports/   # Jinja2 HTML templates for WeasyPrint
│   └── main.py              # FastAPI app, structured logging middleware, CORS & error handlers
├── tests/
│   ├── conftest.py          # Shared fixtures for isolated tests
│   ├── unit/                # Fast, deterministic pytest suite
│   └── ...                  # Live container integration scripts
├── .dockerignore
├── .env.example
├── Dockerfile               # Multi-stage build with uv and non-root user
└── pyproject.toml
```

---

## Security Highlights

* **User & Scheduler RBAC:** Public registration (`POST /sgir/v1/crud/users/`) always assigns the non-privileged `Operator` role (`id_rol = 2`). Listing/deleting users and pausing/resuming the scheduler require `Admin` (`id_rol = 1`).
* **Authenticated Endpoints:** All reports (`/assets/*`, `/backups/*`), CMDB CRUD, monitoring endpoints, and `/health/ping` require a valid Bearer JWT.
* **Credential Protection:** User passwords are hashed with `bcrypt`; remote SSH/DB credentials are encrypted at rest with cached Fernet keys and never returned in API responses.
* **Defense in Depth:** `shlex.quote()` on SSH commands, SFTP path-traversal validation, configurable `CORS_ORIGINS`, and sanitized HTTP 500 responses when `DEBUG=false`.
