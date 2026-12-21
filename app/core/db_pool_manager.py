import logging
import threading

from pymongo import MongoClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

logger = logging.getLogger("db_pool_manager")


class DBConnectionPool:
    """
    Administrador thread-safe de conexiones persistentes para bases de datos remotas.
    Mantiene Engines/sessionmakers de SQLAlchemy y Clientes de MongoDB para evitar reconexiones.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._engines = {}
        self._sessionmakers = {}
        self._mongo_clients = {}

    @staticmethod
    def _build_rdbms_engine(pool_key: str, url: str):
        """Crea y valida un Engine SQLAlchemy, con fallback de charset para MySQL legacy."""
        engine = create_engine(
            url,
            pool_size=5,
            max_overflow=10,
            pool_recycle=3600,
            pool_pre_ping=True,
        )
        try:
            with engine.connect():
                pass
            return engine
        except Exception as e:
            orig_err = getattr(e, "orig", None)
            if not (orig_err and len(orig_err.args) > 0 and orig_err.args[0] == 1115 and "charset=utf8mb4" in url):
                engine.dispose()
                raise

            engine.dispose()
            for fallback_charset in ("utf8", "latin1"):
                fallback_url = url.replace("charset=utf8mb4", f"charset={fallback_charset}")
                logger.warning(
                    "Charset no soportado para %s. Reintentando automáticamente con %s.",
                    pool_key,
                    fallback_charset,
                )
                fallback_engine = create_engine(
                    fallback_url,
                    pool_size=5,
                    max_overflow=10,
                    pool_recycle=3600,
                    pool_pre_ping=True,
                )
                try:
                    with fallback_engine.connect():
                        pass
                    return fallback_engine
                except Exception as e2:
                    fallback_engine.dispose()
                    orig_err2 = getattr(e2, "orig", None)
                    if not (orig_err2 and len(orig_err2.args) > 0 and orig_err2.args[0] == 1115):
                        raise
            raise

    def get_rdbms_session(self, pool_key: str, url: str):
        """Obtiene o crea un Engine + sessionmaker cacheado y retorna una sesión."""
        with self._lock:
            session_factory = self._sessionmakers.get(pool_key)
            if session_factory is None:
                logger.info("Creando nuevo Engine persistente para: %s", pool_key)
                engine = self._build_rdbms_engine(pool_key, url)
                session_factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
                self._engines[pool_key] = engine
                self._sessionmakers[pool_key] = session_factory

        return session_factory()

    def get_mongo_client(self, pool_key: str, url: str):
        """Obtiene o crea un cliente persistente de MongoDB de forma thread-safe."""
        with self._lock:
            client = self._mongo_clients.get(pool_key)
            if client is None:
                logger.info("Creando nuevo Cliente MongoDB persistente para: %s", pool_key)
                client = MongoClient(url, serverSelectionTimeoutMS=5000)
                self._mongo_clients[pool_key] = client
            return client

    def close_all(self):
        """Cierra todos los pools al apagar la aplicación."""
        with self._lock:
            for key, engine in self._engines.items():
                engine.dispose()
                logger.info("Engine disposal: %s", key)

            for key, client in self._mongo_clients.items():
                client.close()
                logger.info("Mongo client closed: %s", key)

            self._engines.clear()
            self._sessionmakers.clear()
            self._mongo_clients.clear()


# Instancia global del pool
db_pool = DBConnectionPool()
