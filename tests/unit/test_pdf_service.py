"""Unit tests for HTML report templates, Jinja2 autoescaping, and PDF pipeline."""

from types import SimpleNamespace

from app.routes.reports.report_routes import _format_user_label
from app.services.reports.pdf_service import (
    generate_general_sre_pdf,
    render_backup_report_html,
    render_db_inventory_html,
    render_general_sre_html,
    render_sre_sla_html,
)


def test_general_sre_template_renders_real_data_not_mockup():
    html = render_general_sre_html(
        servidores=[
            {
                "nombre": "Nodo Real Prod",
                "ip": "10.0.0.5",
                "cpu": 112.5,
                "ram": 64.2,
                "criticidad": "Crítico",
                "status_sre": "critical",
            }
        ],
        databases=[
            {"ip": "10.0.0.5", "motor": "MySQL 8", "nombre": "ventas_db", "tamano_mb": "250.50"},
        ],
        total_alerts=2,
        usuario_nombre="Ana Perez (ana@uaemex.mx)",
        total_instancias=4,
        peso_total_db=250.5,
    )

    assert "Mockup" not in html
    assert "srv-mysql-prod-01" not in html
    assert "Nodo Real Prod" in html
    assert "10.0.0.5" in html
    assert "ventas_db" in html
    assert "250.50 MB" in html
    assert "Ana Perez (ana@uaemex.mx)" in html
    # CPU > 100% must be clamped to 100% for the progress bar width
    assert "width: 100%;" in html


def test_general_sre_template_empty_states():
    html = render_general_sre_html(
        servidores=[],
        databases=[],
        total_alerts=0,
        usuario_nombre="Admin",
        total_instancias=0,
        peso_total_db=0.0,
    )

    assert "No se encontraron servidores activos" in html
    assert "No se han registrado bases de datos activas" in html


def test_jinja2_autoescaping_prevents_html_injection():
    payload = '<script>alert("xss")</script>'
    html = render_db_inventory_html(
        databases=[{"ip": "10.0.0.1", "motor": "MySQL 8", "nombre": payload, "tamano_mb": 12.5}],
        peso_total=12.5,
        usuario_nombre=payload,
    )

    assert payload not in html
    assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in html


def test_sre_sla_and_backup_templates_render_cleanly():
    sla_html = render_sre_sla_html(
        servidores_sla=[
            {
                "nombre": "ubuntu_stable",
                "ip": "10.89.1.5",
                "total_checks": 100,
                "success_checks": 99,
                "failed_checks": 1,
                "sla_percent": 99.0,
            }
        ],
        incidentes=[
            {
                "fecha": "2026-12-21 10:00:00",
                "servidor": "ubuntu_stable",
                "ip": "10.89.1.5",
                "descripcion": "CPU > 90%",
                "nivel_alerta": "Critical",
                "estado": "Abierta",
            }
        ],
        average_sla=99.0,
        total_incidents=1,
        total_days=30,
        lowest_sla_srv="ubuntu_stable (99.0%)",
        usuario_nombre="SRE User",
    )
    assert "ubuntu_stable" in sla_html
    assert "status-critical" in sla_html

    backup_html = render_backup_report_html(
        backups=[
            {
                "ip": "10.89.1.5",
                "servidor": "ubuntu_stable",
                "motor": "MySQL 8",
                "nombre_archivo": "Rsp_ventas_20261221.sql",
                "tamano_mb": 15.0,
                "estado_ejecucion": "Éxito",
                "id_estado_ejecucion": 4,
                "fecha_descubrimiento": "2026-12-21T12:00:00Z",
            }
        ],
        peso_total=15.0,
        usuario_nombre="SRE User",
    )
    assert "Rsp_ventas_20261221.sql" in backup_html
    assert "A4 landscape" in backup_html
    assert "2026-12-21 12:00:00" in backup_html


def test_format_user_label():
    user = SimpleNamespace(nombres="Carlos", apellidos="Lopez", email="carlos@uaemex.mx")
    assert _format_user_label(user) == "Carlos Lopez (carlos@uaemex.mx)"
    assert _format_user_label(user, " - Offline") == "Carlos Lopez (carlos@uaemex.mx) - Offline"


def test_generate_general_sre_pdf_produces_valid_pdf_bytes():
    pdf_bytes = generate_general_sre_pdf(
        servidores=[
            {
                "nombre": "mysql8",
                "ip": "mysql8",
                "cpu": 25.0,
                "ram": 40.0,
                "criticidad": "Alto",
                "status_sre": "healthy",
            }
        ],
        databases=[{"ip": "mysql8", "motor": "MySQL 8", "nombre": "sgir_db_8", "tamano_mb": "10.00"}],
        total_alerts=0,
        usuario_nombre="Admin (admin@admin.com)",
        total_instancias=1,
        peso_total_db=10.0,
    )

    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-")
