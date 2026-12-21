"""PostgreSQL connection and schema initialization helpers using psycopg v3."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import psycopg

from src.common.config import Settings, get_settings


@contextmanager
def get_connection(settings: Settings | None = None) -> Iterator[psycopg.Connection]:
    """Yield an open psycopg v3 connection that closes automatically on exit."""
    cfg = settings or get_settings()
    with psycopg.connect(cfg.dsn) as conn:
        yield conn


def apply_schema(conn: psycopg.Connection, schema_path: Path) -> None:
    """Execute the DDL statements in schema_path within the caller's transaction."""
    sql = schema_path.read_text(encoding="utf-8")
    with conn.cursor() as cur:
        cur.execute(sql)
