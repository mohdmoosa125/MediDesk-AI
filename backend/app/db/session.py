"""Database engine and session dependencies. The engine is created lazily on first use.

Connection pool (see docs/performance.md section 3, F-4/F-5): FastAPI runs sync dependencies
and endpoints in AnyIO's thread pool (40 threads), each as a separate thread hop. A patient
request locks its intake session row in the X-Intake-Token dependency and keeps that connection
(and transaction) while it waits for a thread to run the endpoint. With fewer connections than
threads, an overload burst can leave every thread waiting for a connection while every
connection waits for a thread: requests stall until pool_timeout and fail (measured: with
20 + 10 connections, 300 simulated patients produced 446 pool time-outs; with 40 + 10, the same
load ran at 95 requests/s with no errors). So (pool size + overflow) must stay ABOVE the thread
count. The SQLAlchemy default (5 + 10) was below it and also closed and reopened every
connection beyond 5 on each burst.

Override with DB_POOL_SIZE / DB_MAX_OVERFLOW / DB_POOL_TIMEOUT (seconds) in the environment.
Budget: (pool size + overflow) x API processes + 4 (AI worker engine, services/ai_jobs.py) +
backup/admin logins must stay below PostgreSQL's max_connections (default 100).
"""

import os
from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings

# Connections are opened on demand; at the measured OPD loads about 20 stay open.
DEFAULT_POOL_SIZE = 40
DEFAULT_MAX_OVERFLOW = 10
DEFAULT_POOL_TIMEOUT = 30


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@lru_cache
def get_engine() -> Engine:
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=_env_int("DB_POOL_SIZE", DEFAULT_POOL_SIZE),
        max_overflow=_env_int("DB_MAX_OVERFLOW", DEFAULT_MAX_OVERFLOW),
        # Seconds a request waits for a free connection before it fails (SQLAlchemy default).
        pool_timeout=_env_int("DB_POOL_TIMEOUT", DEFAULT_POOL_TIMEOUT),
        connect_args={"connect_timeout": 3},
        # Database errors are logged with tracebacks; never put the bound values (patient
        # answers, names) into those messages.
        hide_parameters=True,
    )


def get_db() -> Iterator[Session]:
    with Session(bind=get_engine(), expire_on_commit=False) as session:
        yield session
