"""Logging setup. Log lines carry a request ID but never request bodies or patient data."""

import logging
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # An explicit extra={"request_id": ...} wins over the context variable.
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


class DatabaseErrorRedactionFilter(logging.Filter):
    """Database error text can repeat patient values (for example a duplicate-key DETAIL line or
    an invalid input value). Log only the error class and SQLSTATE, never its message."""

    def filter(self, record: logging.LogRecord) -> bool:
        exc_info = record.exc_info
        if not exc_info or exc_info[1] is None:
            return True
        error = exc_info[1]
        chain = []
        while error is not None and len(chain) < 10:
            chain.append(error)
            error = error.__cause__ or error.__context__
        db_errors = [e for e in chain if _is_database_error(e)]
        if not db_errors:
            return True
        first = db_errors[0]
        orig = getattr(first, "orig", None) or first
        sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None) or "-"
        record.msg = (
            f"{record.getMessage()} [database error {type(orig).__name__}, "
            f"SQLSTATE {sqlstate}; details hidden]"
        )
        record.args = ()
        record.exc_info = None
        record.exc_text = None
        return True


def _is_database_error(error: BaseException) -> bool:
    module = type(error).__module__ or ""
    return module.startswith(("sqlalchemy", "psycopg"))


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.addFilter(RequestIdFilter())
    handler.addFilter(DatabaseErrorRedactionFilter())
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s [%(request_id)s] %(name)s: %(message)s")
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
