from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.core.config_core import settings
from app.core.enums import RolUsuario
from app.core.exceptions import AuthenticationException, AuthorizationException
from app.core.security.tokens import is_token_revoked
from app.db.postgres.postgres_connection import get_db
from app.models.user_models import User
from app.schemas import TokenData
from app.services import user_crud

ADMIN_ROLE_ID = RolUsuario.ADMIN
DEFAULT_USER_ROLE_ID = RolUsuario.OPERADOR

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/sgir/v1/crud/users/login")


def get_current_user(db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)) -> User:
    credentials_exception = AuthenticationException(
        detail="No se pudo validar las credenciales"
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        email: str | None = payload.get("sub")
        jti: str | None = payload.get("jti")
        if email is None or is_token_revoked(jti):
            raise credentials_exception
        token_data = TokenData(email=email)
    except JWTError:
        raise credentials_exception

    user = user_crud.get_user_by_email(db, email=token_data.email)
    if user is None:
        raise credentials_exception
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Exige rol de Administrador DBA (id_rol = 1)."""
    if current_user.id_rol != ADMIN_ROLE_ID:
        raise AuthorizationException(
            detail="Se requieren privilegios de administrador para realizar esta acción"
        )
    return current_user


def ensure_self_or_admin(current_user: User, target_user_id: int) -> None:
    """Permite la operación únicamente al propio usuario o a un administrador."""
    if current_user.id_rol != ADMIN_ROLE_ID and current_user.id_usuario != target_user_id:
        raise AuthorizationException(
            detail="No tiene permisos para acceder o modificar la cuenta de otro usuario"
        )
