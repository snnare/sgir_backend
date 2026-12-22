"""HTML template rendering (Jinja2) and PDF generation (WeasyPrint) for SGIR reports."""

import os
from datetime import datetime

from jinja2 import Environment, FileSystemLoader, select_autoescape
from weasyprint import HTML

# Directorios de la aplicación
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMPLATES_DIR = os.path.join(BASE_DIR, "templates", "reports")
STATIC_ASSETS_DIR = os.path.join(BASE_DIR, "static", "assets")

# Configurar el entorno de Jinja2 con autoescape HTML activo
env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html", "xml"]),
)


def _get_static_asset_urls() -> tuple[str | None, str | None]:
    """Retorna rutas file:// absolutas para el logo y favicon locales si existen."""
    logo_path = os.path.join(STATIC_ASSETS_DIR, "logo_uaemex.png")
    favicon_path = os.path.join(STATIC_ASSETS_DIR, "favicon.png")
    logo_url = f"file://{logo_path}" if os.path.exists(logo_path) else None
    favicon_url = f"file://{favicon_path}" if os.path.exists(favicon_path) else None
    return logo_url, favicon_url


def render_db_inventory_html(databases: list, peso_total: float, usuario_nombre: str) -> str:
    """Renderiza el HTML del inventario CMDB de bases de datos."""
    logo_url, favicon_url = _get_static_asset_urls()
    template = env.get_template("db_inventory_template.html")
    fecha_actual = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    databases_formatted = [
        {
            "ip": db.get("ip", "N/D"),
            "motor": db.get("motor", "N/D"),
            "nombre": db.get("nombre", "N/D"),
            "tamano_mb": f"{float(db.get('tamano_mb') or 0):,.2f}",
        }
        for db in databases
    ]

    return template.render(
        fecha=fecha_actual,
        usuario_generador=usuario_nombre,
        databases=databases_formatted,
        peso_total=f"{peso_total:,.2f}",
        logo_url=logo_url,
        favicon_url=favicon_url,
    )


def generate_db_inventory_pdf(databases: list, peso_total: float, usuario_nombre: str) -> bytes:
    """Genera el PDF del inventario CMDB de bases de datos con WeasyPrint."""
    html_content = render_db_inventory_html(databases, peso_total, usuario_nombre)
    return HTML(string=html_content).write_pdf()


def render_general_sre_html(
    servidores: list,
    databases: list,
    total_alerts: int,
    usuario_nombre: str,
    total_instancias: int | None = None,
    peso_total_db: float | None = None,
) -> str:
    """Renderiza el HTML del reporte consolidado general SRE."""
    logo_url, favicon_url = _get_static_asset_urls()
    template = env.get_template("general_infrastructure_template.html")
    fecha_actual = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    resolved_instancias = (
        total_instancias
        if total_instancias is not None
        else len({(db.get("ip"), db.get("motor")) for db in databases})
    )

    if peso_total_db is None:
        computed_total = 0.0
        for db in databases:
            raw_size = db.get("tamano_mb", 0)
            try:
                computed_total += float(str(raw_size).replace(",", ""))
            except (TypeError, ValueError):
                pass
        peso_total_db = computed_total

    return template.render(
        titulo_reporte="Reporte Consolidado de SRE e Infraestructura",
        tipo_reporte="Consolidado General de Infraestructura (Offline)",
        fecha=fecha_actual,
        usuario_generador=usuario_nombre,
        total_servidores=len(servidores),
        total_instancias=resolved_instancias,
        total_databases=len(databases),
        total_alertas_activas=total_alerts,
        servidores=servidores,
        databases=databases,
        peso_total_db=f"{peso_total_db:,.2f}",
        logo_url=logo_url,
        favicon_url=favicon_url,
    )


def generate_general_sre_pdf(
    servidores: list,
    databases: list,
    total_alerts: int,
    usuario_nombre: str,
    total_instancias: int | None = None,
    peso_total_db: float | None = None,
) -> bytes:
    """Genera el PDF del reporte consolidado general SRE con WeasyPrint."""
    html_content = render_general_sre_html(
        servidores=servidores,
        databases=databases,
        total_alerts=total_alerts,
        usuario_nombre=usuario_nombre,
        total_instancias=total_instancias,
        peso_total_db=peso_total_db,
    )
    return HTML(string=html_content).write_pdf()


def render_sre_sla_html(
    servidores_sla: list,
    incidentes: list,
    average_sla: float,
    total_incidents: int,
    total_days: int,
    lowest_sla_srv: str,
    usuario_nombre: str,
) -> str:
    """Renderiza el HTML del reporte mensual de SLA e incidentes SRE."""
    logo_url, favicon_url = _get_static_asset_urls()
    template = env.get_template("sre_sla_uptime_template.html")
    fecha_actual = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    return template.render(
        titulo_reporte="Reporte Mensual de SLA e Incidentes SRE",
        fecha=fecha_actual,
        usuario_generador=usuario_nombre,
        average_sla=f"{average_sla:,.2f}",
        total_incidents=total_incidents,
        total_monitored_days=total_days,
        lowest_sla_srv=lowest_sla_srv,
        servidores_sla=servidores_sla,
        incidentes=incidentes,
        logo_url=logo_url,
        favicon_url=favicon_url,
    )


def generate_sre_sla_pdf(
    servidores_sla: list,
    incidentes: list,
    average_sla: float,
    total_incidents: int,
    total_days: int,
    lowest_sla_srv: str,
    usuario_nombre: str,
) -> bytes:
    """Genera el PDF del reporte mensual de SLA e incidentes SRE con WeasyPrint."""
    html_content = render_sre_sla_html(
        servidores_sla=servidores_sla,
        incidentes=incidentes,
        average_sla=average_sla,
        total_incidents=total_incidents,
        total_days=total_days,
        lowest_sla_srv=lowest_sla_srv,
        usuario_nombre=usuario_nombre,
    )
    return HTML(string=html_content).write_pdf()


def render_backup_report_html(backups: list, peso_total: float, usuario_nombre: str) -> str:
    """Renderiza el HTML del reporte de respaldos físicos descubiertos."""
    logo_url, favicon_url = _get_static_asset_urls()
    template = env.get_template("backup_report_template.html")
    fecha_actual = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    backups_formatted = []
    for b in backups:
        tamano = float(b.get("tamano_mb") or 0)
        fd = b.get("fecha_descubrimiento")
        if fd:
            try:
                cleaned_fd = str(fd).replace("Z", "+00:00")
                if "T" in cleaned_fd:
                    fd_str = datetime.fromisoformat(cleaned_fd).strftime("%Y-%m-%d %H:%M:%S")
                else:
                    fd_str = str(fd)
            except Exception:
                fd_str = str(fd)
        else:
            fd_str = "N/D"

        backups_formatted.append(
            {
                "ip": b.get("ip", "N/D"),
                "servidor": b.get("servidor", "N/D"),
                "motor": b.get("motor", "N/D"),
                "nombre_archivo": b.get("nombre_archivo", "N/D"),
                "tamano_mb": f"{tamano:,.2f}",
                "estado_ejecucion": b.get("estado_ejecucion", "Fallo"),
                "id_estado_ejecucion": b.get("id_estado_ejecucion"),
                "fecha_descubrimiento": fd_str,
            }
        )

    return template.render(
        fecha=fecha_actual,
        usuario_generador=usuario_nombre,
        backups=backups_formatted,
        peso_total=f"{peso_total:,.2f}",
        logo_url=logo_url,
        favicon_url=favicon_url,
    )


def generate_backup_report_pdf(backups: list, peso_total: float, usuario_nombre: str) -> bytes:
    """Genera el PDF del reporte de respaldos físicos descubiertos con WeasyPrint."""
    html_content = render_backup_report_html(backups, peso_total, usuario_nombre)
    return HTML(string=html_content).write_pdf()
