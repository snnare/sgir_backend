from fastapi import APIRouter, Depends, HTTPException, status, Query
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List
from datetime import timedelta
from app.db.postgres.postgres_connection import get_db as get_pg_db
from app.schemas import UserCreate, UserResponse, UserLogin, Token, UserUpdate, UserPasswordUpdate
from app.services import user_crud, audit_crud
from app.core.security.hashing import verify_password
from app.core.security.rate_limit import RateLimiter
from app.core.security.tokens import create_access_token, revoke_token
from app.core.dependencies import (
    DEFAULT_USER_ROLE_ID,
    ensure_self_or_admin,
    get_current_user,
    oauth2_scheme,
    require_admin,
)
from app.core.enums import TipoEventoAuditoria
from app.models.user_models import User
from app.core.config_core import settings

router = APIRouter()
login_rate_limiter = RateLimiter(max_requests=20, window_seconds=60)
register_rate_limiter = RateLimiter(max_requests=10, window_seconds=60)

@router.post("/login", response_model=Token, dependencies=[Depends(login_rate_limiter)])
def login_user(
    form_data: OAuth2PasswordRequestForm = Depends(), 
    remember_me: bool = Query(False),
    db: Session = Depends(get_pg_db)
):
    """Inicia sesión para obtener un token de acceso."""
    user = user_crud.get_user_by_email(db, email=form_data.username)
    if not user or not verify_password(form_data.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    # Definir tiempo de expiración
    if remember_me:
        access_token_expires = timedelta(days=settings.ACCESS_TOKEN_EXPIRE_DAYS_REMEMBER)
    else:
        access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    
    access_token = create_access_token(
        data={"sub": user.email}, 
        expires_delta=access_token_expires
    )
    
    # Auditoría: Login
    audit_crud.log_event(
        db=db,
        user_id=user.id_usuario,
        entidad="Usuario",
        entidad_id=user.id_usuario,
        descripcion=f"Inicio de sesión exitoso: {user.email}",
        tipo_evento_id=TipoEventoAuditoria.INICIO_SESION,
    )
    
    return {"access_token": access_token, "token_type": "bearer"}

@router.post("/logout")
def logout_user(
    current_user: User = Depends(get_current_user),
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_pg_db),
):
    """Cierra la sesión del usuario actual revocando el JWT y registrando en auditoría."""
    revoke_token(token)
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=current_user.id_usuario,
        descripcion=f"Cierre de sesión exitoso: {current_user.email}",
        tipo_evento_id=TipoEventoAuditoria.CIERRE_SESION,
    )
    return {"message": "Sesión cerrada exitosamente"}

@router.get("/me", response_model=UserResponse)
def read_user_me(current_user: User = Depends(get_current_user)):
    """Obtiene la información del usuario actual autenticado."""
    return current_user

@router.post("/", response_model=UserResponse, status_code=status.HTTP_201_CREATED, dependencies=[Depends(register_rate_limiter)])
def register_user(user: UserCreate, db: Session = Depends(get_pg_db)):
    """Registra un nuevo usuario (Público). Siempre asigna rol de Operador por seguridad."""
    db_user = user_crud.get_user_by_email(db, email=user.email)
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email ya registrado"
        )
    # Prevenir escalación de privilegios ignorando cualquier id_rol enviado en registro público
    safe_user = user.model_copy(update={"id_rol": DEFAULT_USER_ROLE_ID, "id_estado_usuario": 1})
    new_user = user_crud.create_user(db=db, user=safe_user)
    
    # Auditoría: Registro (ID de usuario es el mismo recién creado por ser público)
    audit_crud.log_event(
        db=db,
        user_id=new_user.id_usuario,
        entidad="Usuario",
        entidad_id=new_user.id_usuario,
        descripcion=f"Registro de nuevo usuario público: {new_user.email}",
        tipo_evento_id=TipoEventoAuditoria.CREACION_USUARIO,
    )
    
    return new_user

@router.get("/", response_model=List[UserResponse])
def read_users(skip: int = 0, limit: int = 100, db: Session = Depends(get_pg_db), current_user: User = Depends(require_admin)):
    """Obtiene la lista de todos los usuarios (Solo Admin)."""
    users = user_crud.get_users(db, skip=skip, limit=limit)
    return users

@router.get("/{user_id}", response_model=UserResponse)
def read_user(user_id: int, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    """Obtiene un usuario por su ID (Solo el propio usuario o Admin)."""
    ensure_self_or_admin(current_user, user_id)
    db_user = user_crud.get_user(db, user_id=user_id)
    if db_user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return db_user


@router.get("/email/{email}", response_model=UserResponse)
def read_user_by_email(email: str, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    """Obtiene un usuario por su correo electrónico (Solo el propio usuario o Admin)."""
    db_user = user_crud.get_user_by_email(db, email=email)
    if db_user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    ensure_self_or_admin(current_user, db_user.id_usuario)
    return db_user


@router.put("/{user_id}", response_model=UserResponse)
def update_user(user_id: int, user_update: UserUpdate, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    """Actualiza la información de un usuario (Solo el propio usuario o Admin)."""
    ensure_self_or_admin(current_user, user_id)
    db_user = user_crud.update_user(db, user_id=user_id, user_update=user_update)
    if db_user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    
    # Auditoría: Modificación
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=user_id,
        descripcion=f"Usuario actualizado: {db_user.email} por {current_user.email}",
        tipo_evento_id=3  # 3: Modificación
    )
    
    return db_user

@router.put("/{user_id}/password")
def update_password(user_id: int, password_update: UserPasswordUpdate, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    """Actualiza exclusivamente la contraseña del usuario validando la anterior (Solo el propio usuario o Admin)."""
    ensure_self_or_admin(current_user, user_id)
    result = user_crud.update_user_password(db, user_id, password_update)
    if result is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if result is False:
        raise HTTPException(status_code=400, detail="La contraseña anterior es incorrecta")
    
    # Auditoría: Modificación de Password
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=user_id,
        descripcion=f"Contraseña actualizada para el usuario ID: {user_id}",
        tipo_evento_id=3  # 3: Modificación
    )
    
    return {"message": "Contraseña actualizada exitosamente"}


@router.put("/email/{email}", response_model=UserResponse)
def update_user_by_email(email: str, user_update: UserUpdate, db: Session = Depends(get_pg_db), current_user: User = Depends(get_current_user)):
    """Actualiza la información de un usuario por su correo electrónico (Solo el propio usuario o Admin)."""
    target = user_crud.get_user_by_email(db, email=email)
    if target is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    ensure_self_or_admin(current_user, target.id_usuario)
    db_user = user_crud.update_user_by_email(db, email=email, user_update=user_update)

    # Auditoría: Modificación
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=db_user.id_usuario,
        descripcion=f"Usuario actualizado por email: {email} por {current_user.email}",
        tipo_evento_id=3  # 3: Modificación
    )
    
    return db_user


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(user_id: int, db: Session = Depends(get_pg_db), current_user: User = Depends(require_admin)):
    """Elimina un usuario por su ID (Solo Admin)."""
    db_user = user_crud.get_user(db, user_id)
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
        
    success = user_crud.delete_user(db, user_id=user_id)
    
    # Auditoría: Eliminación
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=user_id,
        descripcion=f"Usuario eliminado: {db_user.email} por {current_user.email}",
        tipo_evento_id=4  # Eliminación
    )
    
    return None


@router.delete("/email/{email}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_by_email(email: str, db: Session = Depends(get_pg_db), current_user: User = Depends(require_admin)):
    """Elimina un usuario por su correo electrónico (Solo Admin)."""
    db_user = user_crud.get_user_by_email(db, email)
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
        
    success = user_crud.delete_user_by_email(db, email=email)
    
    # Auditoría: Eliminación
    audit_crud.log_event(
        db=db,
        user_id=current_user.id_usuario,
        entidad="Usuario",
        entidad_id=db_user.id_usuario,
        descripcion=f"Usuario eliminado por email: {email} por {current_user.email}",
        tipo_evento_id=4  # Eliminación
    )
    
    return None
