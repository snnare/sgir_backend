import logging
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from icmplib import ping
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.core.exceptions import AssetNotFoundException, CMDBConflictException
from app.db.postgres.postgres_connection import get_db as get_pg_db
from app.models.user_models import User
from app.schemas import ServidorCreate, ServidorResponse, ServidorUpdate
from app.services import audit_crud, infrastructure_crud
from app.services.infrastructure.import_service import process_infrastructure_csv

logger = logging.getLogger("servidor_routes")
router = APIRouter(dependencies=[Depends(get_current_user)])

@router.post("/import-bulk")
async def import_servers_bulk(
    file: UploadFile = File(...),
    db: Session = Depends(get_pg_db),
    current_user: User = Depends(get_current_user)
):
    """
    Carga masiva de servidores, instancias y credenciales mediante un archivo CSV.
    """
    if not file.filename.endswith('.csv'):
        raise HTTPException(status_code=400, detail="El archivo debe ser un CSV")

    contents = await file.read()
    try:
        summary = process_infrastructure_csv(db, contents, current_user.id_usuario)
        return summary
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@router.post("/", response_model=ServidorResponse, status_code=status.HTTP_201_CREATED)
def create_server(servidor: ServidorCreate, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    new_server = infrastructure_crud.create_servidor(db, servidor)

    if not new_server:
        raise CMDBConflictException(
            detail=f"Ya existe un servidor registrado con la IP: {servidor.direccion_ip}"
        )

    # Auditoría
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Servidor",
        entidad_id=new_server.id_servidor,
        descripcion=f"Servidor creado: {new_server.nombre_servidor} ({new_server.direccion_ip})",
        tipo_evento_id=2 # Creación
    )
    return new_server

@router.get("/", response_model=List[ServidorResponse])
def read_servers(skip: int = 0, limit: int = 100, db: Session = Depends(get_pg_db)):
    return infrastructure_crud.get_servidores(db, skip, limit)

@router.get("/{servidor_id}", response_model=ServidorResponse)
def read_server_by_id(servidor_id: int, db: Session = Depends(get_pg_db)):
    db_server = infrastructure_crud.get_servidor(db, servidor_id)
    if not db_server:
        raise AssetNotFoundException(
            asset_type="Servidor",
            detail=f"Servidor no encontrado con el ID: {servidor_id}"
        )
    return db_server

@router.get("/ip/{ip}")
def read_server_by_ip(ip: str, db: Session = Depends(get_pg_db)):
    db_server = infrastructure_crud.get_servidor_by_ip(db, ip)
    if not db_server:
        raise AssetNotFoundException(
            asset_type="Servidor",
            detail=f"Servidor no encontrado con la IP: {ip}"
        )
    return {"message": "Servidor registrado", "server": db_server}

@router.get("/ping/{ip_server}")
def ping_server(ip_server: str):
    """
    Realiza un ping a una IP y devuelve true si es alcanzable, false si no.
    """
    try:
        # Realizamos 1 solo paquete de ping con timeout de 2 segundos
        # privileged=False permite ejecutar ping sin ser root en la mayoría de sistemas Linux/Docker
        host = ping(ip_server, count=1, interval=1, timeout=2, privileged=False)
        return host.is_alive
    except Exception as e:
        logger.warning("Error ejecutando ping a %s: %s", ip_server, e)
        return False

@router.put("/{servidor_id}", response_model=ServidorResponse)
def update_server(servidor_id: int, servidor_update: ServidorUpdate, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    db_server = infrastructure_crud.update_servidor(db, servidor_id, servidor_update)
    if not db_server:
        raise AssetNotFoundException(
            asset_type="Servidor",
            detail=f"No se pudo actualizar, el servidor con ID {servidor_id} no existe"
        )

    # Auditoría
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Servidor",
        entidad_id=servidor_id,
        descripcion=f"Servidor actualizado: {db_server.nombre_servidor}",
        tipo_evento_id=3 # Modificación
    )
    return db_server

@router.delete("/{servidor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_server(servidor_id: int, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    if not infrastructure_crud.delete_servidor(db, servidor_id):
        raise AssetNotFoundException(
            asset_type="Servidor",
            detail=f"No se pudo eliminar, el servidor con ID {servidor_id} no existe"
        )

    # Auditoría
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Servidor",
        entidad_id=servidor_id,
        descripcion=f"Servidor eliminado ID: {servidor_id}",
        tipo_evento_id=4 # Eliminación
    )
    return None
