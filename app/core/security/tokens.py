import threading
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

from jose import JWTError, jwt

from app.core.config_core import settings

# In-memory thread-safe JWT denylist: { jti: exp_timestamp }
_REVOKED_TOKENS: dict[str, float] = {}
_REVOKED_LOCK = threading.Lock()


def _prune_expired_locked(now_ts: float) -> None:
    expired = [jti for jti, exp in _REVOKED_TOKENS.items() if exp <= now_ts]
    for jti in expired:
        del _REVOKED_TOKENS[jti]


def create_access_token(data: dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Genera un token JWT firmado con identificador único (jti) para soportar revocación."""
    to_encode: dict[str, Any] = data.copy()
    if expires_delta:
        expire: datetime = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)

    to_encode.update({"exp": expire, "jti": uuid4().hex})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def revoke_token(token: str) -> bool:
    """Revoca un JWT válido registrando su jti hasta su fecha de expiración."""
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return False

    jti = payload.get("jti")
    exp = payload.get("exp")
    if not jti or not exp:
        return False

    now_ts = datetime.now(timezone.utc).timestamp()
    with _REVOKED_LOCK:
        _prune_expired_locked(now_ts)
        _REVOKED_TOKENS[str(jti)] = float(exp)
    return True


def is_token_revoked(jti: str | None) -> bool:
    """Verifica si el jti de un token fue revocado."""
    if not jti:
        return False
    now_ts = datetime.now(timezone.utc).timestamp()
    with _REVOKED_LOCK:
        _prune_expired_locked(now_ts)
        return jti in _REVOKED_TOKENS


def clear_revoked_tokens() -> None:
    """Limpia la lista de revocación (uso exclusivo en pruebas)."""
    with _REVOKED_LOCK:
        _REVOKED_TOKENS.clear()
