"""Database errors must never put bound values (patient answers, names) into log messages."""

import logging

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.core.config import get_settings
from app.core.logging import DatabaseErrorRedactionFilter
from app.db import session as db_session


def _record_for(error: BaseException) -> logging.LogRecord:
    try:
        raise error
    except BaseException:
        import sys

        return logging.LogRecord(
            "t", logging.ERROR, __file__, 1, "Failed on %s", ("/x",), sys.exc_info()
        )


def test_log_filter_hides_database_error_text(test_database_url):
    from sqlalchemy import create_engine

    engine = create_engine(test_database_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT CAST(:v AS integer)"), {"v": SECRET_VALUE})
    except DBAPIError as error:
        assert SECRET_VALUE in str(error)  # PostgreSQL itself echoes the value
        record = _record_for(error)
    finally:
        engine.dispose()
    assert DatabaseErrorRedactionFilter().filter(record) is True
    formatted = logging.Formatter("%(message)s").format(record)
    assert SECRET_VALUE not in formatted
    assert "SQLSTATE 22P02" in formatted
    assert "Failed on /x" in formatted


def test_log_filter_leaves_other_errors_alone():
    record = _record_for(ValueError("plain"))
    DatabaseErrorRedactionFilter().filter(record)
    assert record.exc_info is not None


SECRET_VALUE = "Synthetic-Answer-Chest-Pain-1234"


def test_app_engine_hides_parameters(monkeypatch, test_database_url):
    monkeypatch.setattr(
        db_session,
        "get_settings",
        lambda: get_settings().model_copy(update={"database_url": test_database_url}),
    )
    db_session.get_engine.cache_clear()
    try:
        engine = db_session.get_engine()
        try:
            with engine.connect() as conn:
                # Fails in PostgreSQL without echoing the value itself; only SQLAlchemy's
                # "[parameters: ...]" suffix could reveal it.
                conn.execute(
                    text("SELECT 1 / 0 WHERE CAST(:v AS text) IS NOT NULL"), {"v": SECRET_VALUE}
                )
        except DBAPIError as error:
            assert SECRET_VALUE not in str(error)
            assert "parameters hidden" in str(error)
        else:  # pragma: no cover - the cast must fail
            raise AssertionError("expected a database error")
        engine.dispose()
    finally:
        db_session.get_engine.cache_clear()
