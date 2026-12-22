"""Report generation routes (PDF & CSV) for CMDB assets, SRE health/SLA, and backups."""

import csv
import io
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import case, func
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.enums import EstadoGeneral
from app.db.postgres.postgres_connection import get_db as get_pg_db
from app.models.infrastructure_models import DBMS, BaseDeDatos, InstanciaDBMS, NivelCriticidad, Servidor
from app.models.monitoring_persistence_models import Alerta, Metrica, Monitoreo, NivelAlerta
from app.models.user_models import User, UserStatus
from app.services.monitoring.ssh_service import LIVE_METRICS_CACHE

router = APIRouter(tags=["Reports"], dependencies=[Depends(get_current_user)])


def _format_user_label(current_user: User, suffix: str = "") -> str:
    """Builds a readable generator label from the authenticated user."""
    full_name = f"{getattr(current_user, 'nombres', '')} {getattr(current_user, 'apellidos', '')}".strip()
    email = getattr(current_user, "email", "")
    if full_name and email:
        base = f"{full_name} ({email})"
    else:
        base = full_name or email or "Administrador de Sistemas (DTIC)"
    return f"{base}{suffix}"


def _format_dbms_display(nombre_dbms: str, version: str) -> str:
    """Normalizes DBMS name + major version (e.g. 'MySQL 8', 'Oracle 19c')."""
    motor_raw = nombre_dbms.lower()
    if "mysql" in motor_raw:
        rdbms_name = "MySQL"
    elif "mongo" in motor_raw:
        rdbms_name = "MongoDB"
    elif "oracle" in motor_raw:
        rdbms_name = "Oracle"
    else:
        rdbms_name = nombre_dbms.split()[0]

    version_parts = []
    for char in version:
        if char.isdigit():
            version_parts.append(char)
        elif char == "." or not char.isalnum():
            break
        else:
            version_parts.append(char)
            break
    version_str = "".join(version_parts) if version_parts else version
    return f"{rdbms_name} {version_str}"


def _query_active_databases(db: Session) -> tuple[list[dict], float]:
    """Fetches active CMDB databases in a single joined query."""
    rows = (
        db.query(
            Servidor.direccion_ip,
            DBMS.nombre_dbms,
            DBMS.version,
            BaseDeDatos.nombre_base,
            BaseDeDatos.tamano_mb,
        )
        .select_from(BaseDeDatos)
        .join(InstanciaDBMS, BaseDeDatos.id_instancia == InstanciaDBMS.id_instancia)
        .join(Servidor, InstanciaDBMS.id_servidor == Servidor.id_servidor)
        .join(DBMS, InstanciaDBMS.id_dbms == DBMS.id_dbms)
        .filter(BaseDeDatos.id_estado_bd == EstadoGeneral.ACTIVO)
        .order_by(DBMS.nombre_dbms, Servidor.direccion_ip, BaseDeDatos.nombre_base)
        .all()
    )

    databases_data: list[dict] = []
    total_size = 0.0
    for r in rows:
        tamano = float(r.tamano_mb or 0)
        databases_data.append(
            {
                "ip": r.direccion_ip,
                "motor": _format_dbms_display(r.nombre_dbms, r.version),
                "nombre": r.nombre_base,
                "tamano_mb": tamano,
            }
        )
        total_size += tamano

    return databases_data, total_size


@router.get("/assets/pdf")
def get_assets_pdf(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Sincroniza en tiempo real las bases de datos y genera un reporte PDF A4."""
    try:
        from app.services.infrastructure.inventory_sync_service import run_bulk_inventory_sync

        run_bulk_inventory_sync(db)
    except Exception:
        pass

    databases_data, total_size = _query_active_databases(db)

    try:
        from app.services.reports.pdf_service import generate_db_inventory_pdf

        pdf_bytes = generate_db_inventory_pdf(
            databases_data,
            total_size,
            _format_user_label(current_user),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte PDF: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_inventario_dbs.pdf"},
    )


@router.get("/assets/pdf-offline")
def get_assets_pdf_offline(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Genera un reporte PDF A4 consultando directamente la CMDB local (Offline)."""
    databases_data, total_size = _query_active_databases(db)

    try:
        from app.services.reports.pdf_service import generate_db_inventory_pdf

        pdf_bytes = generate_db_inventory_pdf(
            databases_data,
            total_size,
            _format_user_label(current_user, " - Offline"),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte PDF offline: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_inventario_dbs_offline.pdf"},
    )


@router.get("/assets/csv")
def get_assets_csv(db: Session = Depends(get_pg_db)):
    """Genera un reporte CSV crudo con el inventario activo de bases de datos (Offline)."""
    databases_data, _ = _query_active_databases(db)

    output = io.StringIO()
    writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["Direccion IP", "Motor DBMS", "Base de Datos", "Tamano (MB)"])
    for item in databases_data:
        writer.writerow([item["ip"], item["motor"], item["nombre"], f"{item['tamano_mb']:.2f}"])

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=reporte_inventario_dbs.csv"},
    )


@router.get("/assets/sre-pdf-offline")
def get_assets_sre_pdf_offline(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Genera un reporte PDF consolidado general de SRE de forma offline sin consultas N+1."""
    servidores_db = (
        db.query(Servidor, NivelCriticidad)
        .join(NivelCriticidad, Servidor.id_nivel_criticidad == NivelCriticidad.id_nivel_criticidad)
        .filter(Servidor.id_estado_servidor == EstadoGeneral.ACTIVO)
        .all()
    )

    # Obtener la última sesión exitosa de monitoreo por servidor en una sola consulta
    latest_subq = (
        db.query(
            Monitoreo.id_servidor,
            func.max(Monitoreo.id_monitoreo).label("max_id"),
        )
        .filter(Monitoreo.id_estado_monitoreo == EstadoGeneral.EXITO)
        .group_by(Monitoreo.id_servidor)
        .subquery()
    )
    latest_sessions = (
        db.query(Monitoreo)
        .join(latest_subq, Monitoreo.id_monitoreo == latest_subq.c.max_id)
        .all()
    )
    latest_by_server = {s.id_servidor: s for s in latest_sessions}

    # Identificar en bloque qué últimas sesiones tuvieron métricas de umbral (>90%)
    latest_ids = [s.id_monitoreo for s in latest_sessions]
    incident_session_ids = (
        {
            row[0]
            for row in db.query(Metrica.id_monitoreo)
            .filter(Metrica.id_monitoreo.in_(latest_ids))
            .distinct()
            .all()
        }
        if latest_ids
        else set()
    )

    ahora = datetime.now(timezone.utc)
    servidores_data = []
    for srv, crit in servidores_db:
        last_session = latest_by_server.get(srv.id_servidor)
        status_sre = "stale"
        if last_session and last_session.fecha_inicio:
            fecha_inicio = last_session.fecha_inicio
            if fecha_inicio.tzinfo is None:
                fecha_inicio = fecha_inicio.replace(tzinfo=timezone.utc)
            if (ahora - fecha_inicio) <= timedelta(minutes=5):
                status_sre = "critical" if last_session.id_monitoreo in incident_session_ids else "healthy"

        live_data = LIVE_METRICS_CACHE.get(srv.id_servidor)
        cpu_val = 0.0
        ram_val = 0.0
        if live_data and isinstance(live_data, str):
            try:
                parts = live_data.split("|")
                cpu_val = float(parts[0])
                ram_val = float(parts[1])
            except Exception:
                pass

        servidores_data.append(
            {
                "nombre": srv.nombre_servidor,
                "ip": srv.direccion_ip,
                "cpu": cpu_val,
                "ram": ram_val,
                "criticidad": crit.nombre_nivel,
                "status_sre": status_sre,
            }
        )

    total_alerts = db.query(Alerta).filter(Alerta.id_estado_alerta == EstadoGeneral.ABIERTA).count()
    total_instancias = (
        db.query(InstanciaDBMS)
        .filter(InstanciaDBMS.id_estado_instancia == EstadoGeneral.ACTIVO)
        .count()
    )
    databases_raw, total_db_size = _query_active_databases(db)
    databases_data = [
        {
            "ip": d["ip"],
            "motor": d["motor"],
            "nombre": d["nombre"],
            "tamano_mb": f"{d['tamano_mb']:,.2f}",
        }
        for d in databases_raw
    ]

    try:
        from app.services.reports.pdf_service import generate_general_sre_pdf

        pdf_bytes = generate_general_sre_pdf(
            servidores=servidores_data,
            databases=databases_data,
            total_alerts=total_alerts,
            usuario_nombre=_format_user_label(current_user),
            total_instancias=total_instancias,
            peso_total_db=total_db_size,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte general SRE PDF: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_general_sre.pdf"},
    )


@router.get("/assets/sre-sla-pdf")
def get_assets_sre_sla_pdf(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Genera un reporte PDF consolidado mensual de SLA e incidentes sin consultas N+1."""
    servidores_db = db.query(Servidor).filter(Servidor.id_estado_servidor == EstadoGeneral.ACTIVO).all()

    # Conteos agregados de monitoreo por servidor en una sola consulta SQL
    check_stats = (
        db.query(
            Monitoreo.id_servidor,
            func.count(Monitoreo.id_monitoreo).label("total"),
            func.sum(
                case((Monitoreo.id_estado_monitoreo == EstadoGeneral.EXITO, 1), else_=0)
            ).label("success"),
        )
        .group_by(Monitoreo.id_servidor)
        .all()
    )
    stats_by_server = {row.id_servidor: (int(row.total or 0), int(row.success or 0)) for row in check_stats}

    servidores_sla = []
    lowest_sla = 100.0
    lowest_sla_name = "N/D"

    for srv in servidores_db:
        total_checks, success_checks = stats_by_server.get(srv.id_servidor, (0, 0))
        failed_checks = total_checks - success_checks
        sla_percent = round((success_checks / total_checks) * 100, 2) if total_checks > 0 else 100.0

        servidores_sla.append(
            {
                "nombre": srv.nombre_servidor,
                "ip": srv.direccion_ip,
                "total_checks": total_checks,
                "success_checks": success_checks,
                "failed_checks": failed_checks,
                "sla_percent": sla_percent,
            }
        )

        if sla_percent < lowest_sla:
            lowest_sla = sla_percent
            lowest_sla_name = f"{srv.nombre_servidor} ({sla_percent}%)"

    average_sla = (
        round(sum(s["sla_percent"] for s in servidores_sla) / len(servidores_sla), 2)
        if servidores_sla
        else 100.0
    )

    alertas_db = (
        db.query(Alerta, Servidor, NivelAlerta, UserStatus)
        .join(Servidor, Alerta.id_servidor == Servidor.id_servidor)
        .join(NivelAlerta, Alerta.id_nivel_alerta == NivelAlerta.id_nivel_alerta)
        .join(UserStatus, Alerta.id_estado_alerta == UserStatus.id_estado)
        .order_by(Alerta.fecha_alerta.desc())
        .limit(30)
        .all()
    )

    incidentes = [
        {
            "fecha": alerta.fecha_alerta.strftime("%Y-%m-%d %H:%M:%S") if alerta.fecha_alerta else "N/D",
            "servidor": srv.nombre_servidor,
            "ip": srv.direccion_ip,
            "descripcion": alerta.descripcion,
            "nivel_alerta": nivel.nombre_nivel,
            "estado": estado.nombre_estado,
        }
        for alerta, srv, nivel, estado in alertas_db
    ]
    total_incidents = len(incidentes)

    date_bounds = db.query(func.min(Monitoreo.fecha_inicio), func.max(Monitoreo.fecha_inicio)).first()
    total_days = 30
    if date_bounds and date_bounds[0] and date_bounds[1]:
        total_days = max(1, (date_bounds[1] - date_bounds[0]).days)

    try:
        from app.services.reports.pdf_service import generate_sre_sla_pdf

        pdf_bytes = generate_sre_sla_pdf(
            servidores_sla=servidores_sla,
            incidentes=incidentes,
            average_sla=average_sla,
            total_incidents=total_incidents,
            total_days=total_days,
            lowest_sla_srv=lowest_sla_name if lowest_sla_name != "N/D" else "Ninguno",
            usuario_nombre=_format_user_label(current_user),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte SRE SLA PDF: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_sre_sla.pdf"},
    )


@router.get("/backups/pdf")
def get_backups_pdf(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Sincroniza respaldos y genera el reporte PDF en formato A4 landscape."""
    try:
        from app.services.infrastructure.inventory_sync_service import run_bulk_inventory_sync

        run_bulk_inventory_sync(db)
    except Exception:
        pass

    from app.services.backups.backup_crud import get_historial_respaldos_enriquecido

    backups_data = get_historial_respaldos_enriquecido(db)
    total_size = sum(float(b.get("tamano_mb") or 0.0) for b in backups_data)

    try:
        from app.services.reports.pdf_service import generate_backup_report_pdf

        pdf_bytes = generate_backup_report_pdf(
            backups_data,
            total_size,
            _format_user_label(current_user),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte PDF de respaldos: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_respaldos_dbs.pdf"},
    )


@router.get("/backups/pdf-offline")
def get_backups_pdf_offline(
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user),
):
    """Genera un reporte PDF de respaldos consultando directamente PostgreSQL local (Offline)."""
    from app.services.backups.backup_crud import get_historial_respaldos_enriquecido

    backups_data = get_historial_respaldos_enriquecido(db)
    total_size = sum(float(b.get("tamano_mb") or 0.0) for b in backups_data)

    try:
        from app.services.reports.pdf_service import generate_backup_report_pdf

        pdf_bytes = generate_backup_report_pdf(
            backups_data,
            total_size,
            _format_user_label(current_user, " - Offline"),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al generar el reporte PDF offline de respaldos: {e}")

    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=reporte_respaldos_dbs_offline.pdf"},
    )


@router.get("/backups/csv")
def get_backups_csv(db: Session = Depends(get_pg_db)):
    """Genera un reporte CSV con el historial enriquecido de respaldos físicos."""
    from app.services.backups.backup_crud import get_historial_respaldos_enriquecido

    backups_data = get_historial_respaldos_enriquecido(db)

    output = io.StringIO()
    writer = csv.writer(output, delimiter=",", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(
        [
            "Servidor",
            "Direccion IP",
            "Motor DBMS",
            "Archivo de Respaldo",
            "Tamano (MB)",
            "Estado Ejecucion",
            "Fecha Descubrimiento",
        ]
    )
    for b in backups_data:
        writer.writerow(
            [
                b.get("servidor"),
                b.get("ip"),
                b.get("motor"),
                b.get("nombre_archivo"),
                f"{float(b.get('tamano_mb') or 0.0):.2f}",
                b.get("estado_ejecucion"),
                b.get("fecha_descubrimiento"),
            ]
        )

    return StreamingResponse(
        io.BytesIO(output.getvalue().encode("utf-8-sig")),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=reporte_respaldos_dbs.csv"},
    )
