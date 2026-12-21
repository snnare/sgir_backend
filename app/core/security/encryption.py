import base64
from functools import lru_cache

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from app.core.config_core import settings


@lru_cache(maxsize=4)
def _derive_fernet(secret_key: str) -> Fernet:
    """Deriva y cachea la instancia Fernet para evitar ejecutar PBKDF2 en cada llamada."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"sgir_fixed_salt",
        iterations=1000000,
    )
    key_bytes = kdf.derive(secret_key.encode())
    key_base64 = base64.urlsafe_b64encode(key_bytes)
    return Fernet(key_base64)


def _get_fernet() -> Fernet:
    return _derive_fernet(settings.SECRET_KEY)


def encrypt_password(password: str) -> str:
    """Encripta la contraseña para almacenamiento reversible."""
    f = _get_fernet()
    return f.encrypt(password.encode()).decode()


def decrypt_password(token: str) -> str:
    """Desencripta la contraseña para el uso en conexiones remotas."""
    f = _get_fernet()
    return f.decrypt(token.encode()).decode()
