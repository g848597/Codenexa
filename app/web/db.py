"""Слой хранения — PostgreSQL (Supabase).

Совместим по интерфейсу с прошлой SQLite-версией, поэтому repo.py и остальной
код почти не пришлось менять: get_conn()/tx() по-прежнему отдают объект с
.execute(...)/.executemany(...), у курсора есть .fetchone()/.fetchall(), а
после INSERT доступен .lastrowid (как в sqlite3), хотя в Postgres это
реализовано через INSERT ... RETURNING id.
"""
import re
import threading
from contextlib import contextmanager

import psycopg2
import psycopg2.extras
from psycopg2 import OperationalError

from app.web.config import settings

_local = threading.local()
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+\w+", re.IGNORECASE)


def _connect():
    conn = psycopg2.connect(settings.DATABASE_URL, sslmode="require")
    conn.autocommit = True  # обычные чтения/одиночные запросы коммитятся сразу
    return conn


def _get_raw_conn():
    """Отдаёт живое соединение psycopg2 для текущего потока, переоткрывая его,
    если оно закрыто или порвалось (частая ситуация с удалённой БД после
    простоя — важно для долгоживущего процесса на сервере)."""
    conn = getattr(_local, "conn", None)
    if conn is not None and not conn.closed:
        try:
            with conn.cursor() as probe:
                probe.execute("SELECT 1")
            return conn
        except OperationalError:
            pass
    conn = _connect()
    _local.conn = conn
    return conn


class _CursorWrapper:
    def __init__(self, cursor):
        self._cursor = cursor
        self.lastrowid = None

    def execute(self, query, params=()):
        q = query.replace("?", "%s")
        is_insert = bool(_INSERT_RE.match(q)) and "RETURNING" not in q.upper()
        if is_insert:
            q = q.rstrip().rstrip(";") + " RETURNING id"
        self._cursor.execute(q, params)
        if is_insert:
            row = self._cursor.fetchone()
            self.lastrowid = row["id"] if row else None
        return self

    def executemany(self, query, seq_of_params):
        self._cursor.executemany(query.replace("?", "%s"), list(seq_of_params))
        return self

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self):
        return self._cursor.fetchall()

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _ConnWrapper:
    def __init__(self, conn):
        self._conn = conn

    def execute(self, query, params=()):
        cur = _CursorWrapper(self._conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor))
        return cur.execute(query, params)

    def executemany(self, query, seq_of_params):
        cur = _CursorWrapper(self._conn.cursor())
        return cur.executemany(query, seq_of_params)

    def commit(self):
        self._conn.commit()

    def rollback(self):
        self._conn.rollback()


def get_conn():
    """Для одиночных запросов (в основном чтение) — каждый стейтмент коммитится сам."""
    return _ConnWrapper(_get_raw_conn())


@contextmanager
def tx():
    """Для записи в несколько шагов — атомарно, с commit/rollback в конце блока."""
    conn = _get_raw_conn()
    conn.autocommit = False
    wrapper = _ConnWrapper(conn)
    try:
        yield wrapper
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.autocommit = True


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    telegram_id BIGINT UNIQUE,
    email TEXT UNIQUE,
    password_hash TEXT,
    google_id TEXT UNIQUE,
    yandex_id TEXT UNIQUE,
    first_name TEXT,
    last_name TEXT,
    avatar_url TEXT,
    totp_secret TEXT,
    totp_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS sessions (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_id TEXT UNIQUE NOT NULL,
    user_agent TEXT,
    ip TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    revoked BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS oauth_links (
    id BIGSERIAL PRIMARY KEY,
    provider TEXT NOT NULL,
    state TEXT UNIQUE NOT NULL,
    code TEXT UNIQUE,
    user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    consumed BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS payments (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    external_id TEXT,
    plan TEXT,
    amount TEXT,
    currency TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    paid_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_payments_user ON payments(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- Раздел "Инвесторы". status: draft | published | hidden.
CREATE TABLE IF NOT EXISTS investors (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    position TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT '',
    company TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    investment_amount TEXT,
    investment_amount_value DOUBLE PRECISION,
    currency TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    photo_url TEXT,
    website_url TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_investors_status_order ON investors(status, sort_order);
"""

# Колонки, добавленные ПОСЛЕ первого релиза таблицы investors — на случай,
# если схема уже была создана раньше без них. Идемпотентно.
_INVESTOR_MIGRATIONS = (
    ("investors", "investment_amount_value", "DOUBLE PRECISION"),
    ("investors", "currency", "TEXT"),
)


def _run_migrations(conn):
    with conn.cursor() as cur:
        for table, column, col_type in _INVESTOR_MIGRATIONS:
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = %s AND column_name = %s",
                (table, column),
            )
            if not cur.fetchone():
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")


def init_db():
    conn = _get_raw_conn()
    with conn.cursor() as cur:
        cur.execute(SCHEMA)
    _run_migrations(conn)
