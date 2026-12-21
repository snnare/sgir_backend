import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.backup_models import PoliticaRespaldo, Respaldo
from app.models.user_models import UserStatus

logger = logging.getLogger("retention_manager")


def run_backup_retention_policy(db: Session) -> int:
    """
    Identifica y marca como 'Expirado' los registros de respaldo
    que superen los días de retención definidos en su política.
    """
    try:
        status_expirado = db.query(UserStatus).filter(UserStatus.nombre_estado == "Expirado").first()
        if not status_expirado:
            status_expirado = UserStatus(nombre_estado="Expirado")
            db.add(status_expirado)
            db.commit()
            db.refresh(status_expirado)
            logger.info("Estado 'Expirado' creado con ID: %s", status_expirado.id_estado)

        expirado_id = status_expirado.id_estado
        ahora = datetime.now(timezone.utc)

        # Una sola consulta JOIN evitando el patrón N+1
        rows = (
            db.query(Respaldo, PoliticaRespaldo)
            .join(PoliticaRespaldo, Respaldo.id_politica == PoliticaRespaldo.id_politica)
            .filter(Respaldo.id_estado_ejecucion != expirado_id)
            .all()
        )

        count = 0
        for res, politica in rows:
            if not res.fecha_inicio:
                continue

            fecha_inicio = res.fecha_inicio
            if fecha_inicio.tzinfo is None:
                fecha_inicio = fecha_inicio.replace(tzinfo=timezone.utc)

            fecha_limite = fecha_inicio + timedelta(days=politica.retencion_dias)
            if ahora > fecha_limite:
                res.id_estado_ejecucion = expirado_id
                count += 1

        if count > 0:
            db.commit()
            logger.info("Se marcaron %d respaldos como 'Expirado'.", count)

        return count

    except Exception as e:
        db.rollback()
        logger.error("Error en run_backup_retention_policy: %s", e)
        raise
