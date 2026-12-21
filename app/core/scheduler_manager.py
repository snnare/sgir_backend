import logging
from concurrent.futures import ThreadPoolExecutor

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.schedulers.base import STATE_PAUSED, STATE_RUNNING

from app.core.config_core import settings
from app.core.ssh_orchestrator import close_all_ssh_connections
from app.services.monitoring.scheduler_tasks import (
    backup_retention_task,
    bulk_monitor_by_criticality,
    retention_policy_task,
)

logger = logging.getLogger("scheduler_manager")

# Pool de hilos dedicado para tareas de I/O (SSH/DB), alineado con el pool de PostgreSQL
scheduler_executor = ThreadPoolExecutor(max_workers=settings.SCHEDULER_MAX_WORKERS)

scheduler = AsyncIOScheduler()


def start_scheduler():
    """Configura e inicia las tareas programadas por criticidad con protección anti-solapamiento."""
    job_defaults = {"replace_existing": True, "max_instances": 1, "coalesce": True}

    # 1. CRÍTICO
    scheduler.add_job(
        bulk_monitor_by_criticality,
        "interval",
        seconds=settings.SCHEDULER_INTERVAL_CRITICAL_SEC,
        args=[4],
        id="monitor_critico",
        **job_defaults,
    )

    # 2. ALTO
    scheduler.add_job(
        bulk_monitor_by_criticality,
        "interval",
        seconds=settings.SCHEDULER_INTERVAL_HIGH_SEC,
        args=[3],
        id="monitor_alto",
        **job_defaults,
    )

    # 3. MEDIO
    scheduler.add_job(
        bulk_monitor_by_criticality,
        "interval",
        seconds=settings.SCHEDULER_INTERVAL_MEDIUM_SEC,
        args=[2],
        id="monitor_medio",
        **job_defaults,
    )

    # 4. BAJO
    scheduler.add_job(
        bulk_monitor_by_criticality,
        "interval",
        seconds=settings.SCHEDULER_INTERVAL_LOW_SEC,
        args=[1],
        id="monitor_bajo",
        **job_defaults,
    )

    # 5. RETENCIÓN MÉTRICAS: Limpieza de datos antiguos cada 24 horas (3 AM)
    scheduler.add_job(
        retention_policy_task,
        "cron",
        hour=3,
        minute=0,
        id="retention_policy",
        **job_defaults,
    )

    # 6. EXPIRACIÓN DE RESPALDOS: Cada noche (4 AM)
    scheduler.add_job(
        backup_retention_task,
        "cron",
        hour=4,
        minute=0,
        id="backup_retention",
        **job_defaults,
    )

    scheduler.start()
    logger.info(
        "Scheduler iniciado (Intervalos: %s/%s/%s/%ss | Retenciones: 3/4 AM).",
        settings.SCHEDULER_INTERVAL_CRITICAL_SEC,
        settings.SCHEDULER_INTERVAL_HIGH_SEC,
        settings.SCHEDULER_INTERVAL_MEDIUM_SEC,
        settings.SCHEDULER_INTERVAL_LOW_SEC,
    )


def pause_scheduler():
    """Pausa temporalmente todas las tareas del scheduler sin destruir el pool."""
    if scheduler.running:
        scheduler.pause()
        logger.info("Scheduler pausado.")
        return True
    return False


def resume_scheduler():
    """Reanuda las tareas del scheduler."""
    if scheduler.running:
        scheduler.resume()
        logger.info("Scheduler reanudado.")
        return True
    return False


def get_scheduler_status():
    """Devuelve el estado actual del scheduler."""
    if not scheduler.running:
        return "stopped"
    if scheduler.state == STATE_PAUSED:
        return "paused"
    if scheduler.state == STATE_RUNNING:
        return "running"
    return "stopped"


def stop_scheduler():
    """Detiene el scheduler y libera el pool de hilos y conexiones SSH/DB."""
    from app.core.db_pool_manager import db_pool

    scheduler.shutdown()
    scheduler_executor.shutdown(wait=True)
    close_all_ssh_connections()
    db_pool.close_all()
    logger.info("Scheduler, Pool de hilos, Conexiones SSH y DB detenidos.")
