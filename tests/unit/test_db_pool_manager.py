"""Unit tests for PostgreSQL pool tuning and thread-safe DBConnectionPool."""

from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, patch

from app.core.config_core import settings
from app.core.db_pool_manager import DBConnectionPool
from app.db.postgres import postgres_connection


def test_postgres_engine_pool_is_tuned():
    pool = postgres_connection.engine.pool
    assert pool._pre_ping is True
    assert pool.size() == settings.POSTGRES_POOL_SIZE
    assert pool._max_overflow == settings.POSTGRES_MAX_OVERFLOW
    assert pool._recycle == settings.POSTGRES_POOL_RECYCLE


def test_db_pool_caches_engine_and_sessionmaker_thread_safely():
    pool = DBConnectionPool()
    fake_engine = MagicMock()
    build_calls = 0

    def _fake_build(pool_key: str, url: str):
        nonlocal build_calls
        build_calls += 1
        return fake_engine

    with patch.object(DBConnectionPool, "_build_rdbms_engine", side_effect=_fake_build):
        with ThreadPoolExecutor(max_workers=12) as executor:
            futures = [
                executor.submit(pool.get_rdbms_session, "srv1_mysql", "sqlite:///:memory:")
                for _ in range(24)
            ]
            sessions = [f.result() for f in futures]

    assert build_calls == 1
    assert len(sessions) == 24
    assert len(pool._engines) == 1
    assert len(pool._sessionmakers) == 1

    pool.close_all()
    fake_engine.dispose.assert_called_once()
    assert len(pool._engines) == 0
    assert len(pool._sessionmakers) == 0


def test_db_pool_caches_and_closes_mongo_client():
    pool = DBConnectionPool()
    fake_client = MagicMock()

    with patch("app.core.db_pool_manager.MongoClient", return_value=fake_client) as mock_mongo:
        c1 = pool.get_mongo_client("mongo_1", "mongodb://localhost:27017")
        c2 = pool.get_mongo_client("mongo_1", "mongodb://localhost:27017")

    assert c1 is fake_client
    assert c2 is fake_client
    mock_mongo.assert_called_once()

    pool.close_all()
    fake_client.close.assert_called_once()
    assert len(pool._mongo_clients) == 0
