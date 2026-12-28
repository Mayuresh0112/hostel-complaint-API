import logging
from contextlib import contextmanager
from typing import Generator, Optional

import pymysql
from dbutils.pooled_db import PooledDB
from pymysql.connections import Connection
from pymysql.cursors import DictCursor

from app.config import get_settings

logger = logging.getLogger(__name__)

_pool: Optional[PooledDB] = None


def init_pool() -> PooledDB:
    """Initialize the shared PyMySQL connection pool for TiDB Cloud."""
    global _pool
    if _pool is not None:
        return _pool

    settings = get_settings()
    ssl_ca = settings.resolve_ssl_ca()
    logger.info(
        "Initializing database pool (host=%s, port=%s, db=%s, ca=%s)",
        settings.db_host,
        settings.db_port,
        settings.db_name,
        ssl_ca,
    )

    _pool = PooledDB(
        creator=pymysql,
        mincached=settings.db_pool_min_cached,
        maxcached=settings.db_pool_max_cached,
        maxconnections=settings.db_pool_max_connections,
        blocking=True,
        ping=1,  # Ping connection before reuse to handle idle cloud disconnects
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        database=settings.db_name,
        charset="utf8mb4",
        cursorclass=DictCursor,
        autocommit=False,
        connect_timeout=settings.db_connect_timeout,
        read_timeout=15,
        write_timeout=15,
        ssl_ca=ssl_ca,
        ssl_verify_cert=True,
        ssl_verify_identity=True,
    )
    return _pool


def close_pool() -> None:
    """Close pooled database connections on application shutdown."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None
        logger.info("Database pool closed")


@contextmanager
def get_db_connection() -> Generator[Connection, None, None]:
    """Yield a pooled database connection, committing on success or rolling back on error."""
    pool = init_pool()
    conn = pool.connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            logger.exception("Failed to rollback database transaction")
        raise
    finally:
        conn.close()


def get_db() -> Generator[Connection, None, None]:
    """FastAPI dependency that yields a pooled database connection."""
    with get_db_connection() as conn:
        yield conn


def check_db_connection() -> bool:
    """Run a lightweight query to verify database connectivity."""
    try:
        with get_db_connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1 AS ok")
                row = cursor.fetchone()
                return bool(row and row.get("ok") == 1)
    except Exception:
        logger.exception("Database health check failed")
        return False
