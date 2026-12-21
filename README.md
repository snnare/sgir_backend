# SGIR Backend — Sistema de Gestión de Infraestructura y Respaldos

> 🌐 **Language:** **Español** | [English](README.en.md)

**SGIR Backend** es una API construida con **FastAPI**, **SQLAlchemy 2**, **Alembic** y **PostgreSQL 16** para la observabilidad de infraestructura (SRE), inventario CMDB, monitoreo agentless multi-motor (SSH, MySQL 5/8, Oracle 10g–21c, MongoDB) y gestión/replicación de respaldos con reportes PDF/CSV.

---

## Arquitectura y Módulos

El proyecto sigue una arquitectura modular por dominios bajo el prefijo `/sgir/v1/`:

| Prefijo | Módulo | Responsabilidad |
| :--- | :--- | :--- |
| `/sgir/v1/crud` | **CMDB, Seguridad y Catálogos** | CRUD de usuarios (con RBAC), roles, servidores, particiones, credenciales cifradas (Fernet), instancias, bases de datos, políticas, respaldos, alertas y bitácora |
| `/sgir/v1/m1` | **Monitoreo Activo (SRE)** | Monitoreo de hosts por SSH (moderno y legacy RHEL 4/5), monitoreo modular por criticidad para MySQL 5/8, Oracle y MongoDB, `LIVE_METRICS_CACHE`, `LIVE_DB_CACHE`, control del scheduler y health checks |
| `/sgir/v1/m2` | **Descubrimiento de Activos** | Auto-descubrimiento en paralelo de bases de datos, filesystems (`df -h`) y tareas `crontab` |
| `/sgir/v1/m3` | **Gestión de Respaldos** | Descubrimiento remoto de dumps (`.sql`, `.dmp`, `.archive`, `.gz`), descarga/replicación SFTP con validación de hash y retención automática |
| `/sgir/v1/assets` & `/sgir/v1/backups` | **Reportes (Autenticados)** | Reportes PDF A4 (WeasyPrint + Jinja2) y CSV (UTF-8 BOM) online/offline de inventario CMDB, salud SRE, SLA mensual e historial de respaldos |

---

## Stack Tecnológico

* **Runtime & Gestor de Paquetes:** Python 3.14+ con [`uv`](https://docs.astral.sh/uv/)
* **API & Validación:** FastAPI, Pydantic v2 (`ConfigDict`), `pydantic-settings`
* **Datos & Migraciones:** PostgreSQL 16, SQLAlchemy 2.0 (pool configurado + `pool_pre_ping`), Alembic
* **Monitoreo Remoto:** Paramiko (SSH Pool thread-safe con Keep-Alive), PyMySQL, `oracledb`, PyMongo, `icmplib`
* **Tareas Programadas:** APScheduler (`AsyncIOScheduler` + `ThreadPoolExecutor` con `max_instances=1` y `coalesce=True`)
* **Seguridad:** JWT (`python-jose`), Bcrypt (`bcrypt`), cifrado reversible Fernet cacheado (`cryptography`), RBAC por rol (`app/core/enums.py`), escapado `shlex.quote()` en comandos SSH y protección anti path-traversal en SFTP
* **Reportes:** WeasyPrint + Jinja2
* **Contenedores & Calidad:** Podman / Docker (multi-stage + `.dockerignore`), `pytest`, `pytest-cov`, `ruff`

---

## Inicio Rápido (Desarrollo Local)

### 1. Clonar y configurar variables de entorno
```bash
cp .env.example .env
# Edita .env con tus credenciales y una SECRET_KEY segura
```

### 2. Instalar dependencias con `uv`
```bash
uv sync
```

### 3. Levantar PostgreSQL (Podman o Docker)
Desde el repositorio hermano `SGIR/bd`:
```bash
cd ../SGIR/bd
cp .env.example .env
podman compose up -d db
```

### 4. Ejecutar migraciones de Alembic y arrancar la API
```bash
cd ../sgir_backend
uv run alembic upgrade head
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

La documentación interactiva estará disponible en `http://localhost:8000/docs`.

---

## Despliegue en Contenedor (Podman / Docker)

Construir la imagen directamente:
```bash
podman build -t localhost/sgir-backend:latest .
```

O reconstruir y recrear el contenedor desde `SGIR/bd`:
```bash
cd ../SGIR/bd
podman compose up -d --build --force-recreate backend
```

> **Nota para Podman + SELinux (`Enforcing`):** los volúmenes en `SGIR/bd/docker-compose*.yml` ya incluyen etiquetas `:Z`/`:z` y puertos no privilegiados (`>= 1024`).

---

## Migraciones de Base de Datos (Alembic)

Alembic toma automáticamente `POSTGRES_DATABASE_URL` desde `app/core/config_core.py` y todos los modelos ORM desde `app/models/`:

```bash
# Ver revisión actual
uv run alembic current

# Generar nueva migración tras modificar modelos ORM
uv run alembic revision --autogenerate -m "descripcion del cambio"

# Aplicar migraciones pendientes
uv run alembic upgrade head
```

---

## Pruebas y Calidad de Código

### Pruebas Unitarias y de API Aisladas (sin Docker/Podman)
Utilizan `TestClient`, SQLite en memoria (con adaptadores para `JSONB` y `BigInteger`) y mocks de Paramiko/WeasyPrint:

```bash
# Ejecutar toda la suite aislada
uv run pytest

# Ejecutar con reporte de cobertura
uv run pytest --cov=app --cov-report=term-missing

# Linter con Ruff
uv run ruff check tests/
```

### Pruebas de Integración en Vivo (requiere contenedores activos)
Las suites en `tests/00_base.py`, `tests/01_basic_test_api.py`, `tests/crud/`, `tests/m1/`, `tests/m3/` y `tests/reports/` realizan peticiones HTTP reales contra `http://localhost:8000`:

```bash
uv run python -m unittest tests/00_base.py tests/01_basic_test_api.py -v
```

---

## Estructura de Carpetas

```text
sgir_backend/
├── alembic/                 # Migraciones versionadas de PostgreSQL
├── alembic.ini
├── app/
│   ├── core/                # Config, enums, dependencias RBAC, pools (DB/SSH), scheduler, seguridad
│   ├── db/postgres/         # Conexión y sesión principal de PostgreSQL
│   ├── models/              # Modelos ORM SQLAlchemy 2
│   ├── routes/
│   │   ├── core_crud/       # Endpoints CRUD (security, audit, catalogs, infrastructure, backups)
│   │   ├── healths/         # Health checks (PostgreSQL e ICMP ping)
│   │   ├── monitoring/      # M1 (hosts & DBs), M2 (discovery), M3 (backups)
│   │   └── reports/         # Reportes PDF y CSV (activos, SRE, SLA, respaldos)
│   ├── schemas/             # Esquemas Pydantic v2 (ConfigDict)
│   ├── services/            # Lógica de negocio, colectores SSH/DB, replicación, retención y PDFs
│   ├── templates/reports/   # Plantillas HTML Jinja2 para WeasyPrint
│   └── main.py              # App FastAPI, middleware de logging, CORS y manejadores globales
├── tests/
│   ├── conftest.py          # Fixtures compartidos para pruebas aisladas
│   ├── unit/                # Suite pytest rápida y determinista
│   └── ...                  # Pruebas de integración contra contenedores en vivo
├── .dockerignore
├── .env.example
├── Dockerfile               # Build multi-stage con uv y usuario no privilegiado
└── pyproject.toml
```

---

## Seguridad Implementada

* **RBAC en Usuarios y Scheduler:** El registro público (`POST /sgir/v1/crud/users/`) asigna siempre rol `Operador` (`id_rol = 2`); el listado global, borrado de usuarios y control del scheduler requieren `Administrador` (`id_rol = 1`).
* **Endpoints Protegidos:** Reportes (`/assets/*`, `/backups/*`), CMDB, monitoreo y `/health/ping` exigen token JWT Bearer válido.
* **Cifrado y Credenciales:** Contraseñas de usuarios con `bcrypt`; credenciales remotas SSH/DB cifradas en reposo con Fernet (clave derivada y cacheada en memoria) y nunca expuestas en respuestas.
* **Defensa en Profundidad:** Escapado `shlex.quote()` en comandos SSH, validación anti path-traversal en descargas SFTP, CORS configurable vía `CORS_ORIGINS`, y ocultamiento de detalles internos en errores HTTP 500 cuando `DEBUG=false`.
