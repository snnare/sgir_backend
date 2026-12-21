from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import text
from app.core.dependencies import get_current_user
from app.db.postgres.postgres_connection import get_db as get_pg_db
from app.models.user_models import User
from pydantic import BaseModel
from icmplib import ping

router = APIRouter(prefix="/health", tags=["Health Checks"])

class PingRequest(BaseModel):
    ip: str

@router.get("/postgres")
def health_postgres(db: Session = Depends(get_pg_db)):
    try:
        result = db.execute(text("SELECT 1 + 1 AS sum")).fetchone()
        return {"status": "ok", "db": "PostgreSQL", "result": result[0]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"PostgreSQL failed: {str(e)}")

@router.post("/ping")
def ping_host(request: PingRequest, current_user: User = Depends(get_current_user)):
    """Realiza un ping a una IP usando icmplib y devuelve true si es alcanzable, false si no."""
    try:
        # privileged=False permite ejecutar ping sin ser root usando sockets UDP (Linux)
        host = ping(request.ip, count=1, interval=1, timeout=2, privileged=False)
        return host.is_alive
    except Exception as e:
        # Si falla por falta de permisos de socket, devolvemos false o registramos el error
        print(f"Error ejecutando ping: {str(e)}")
        return False

