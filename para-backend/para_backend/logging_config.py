"""
Centralized, container-aware logging configuration for para_backend.

Directory layout under ``LOG_DIR`` (mounted consistently as ``./logs:/app/logs``
across all containers):

    logs/
    ├── <service_name>/            # e.g. api_ingestion, api_panel, api_public,
    │   │                          #      worker_ingestion_db, worker_ingestion_api, ...
    │   ├── debug.log              # DEBUG only (when DEBUG=True)
    │   ├── info.log               # INFO only
    │   ├── warning.log            # WARNING only
    │   └── error.log              # ERROR and CRITICAL
    └── municipality_shrz/
        ├── access.log             # One-line ledger of every municipality request (OK / FAIL)
        └── error.log              # Detailed municipality warnings, errors, retries, and recoveries

All file handlers use size-based rotation (default 4 MB, 10 backups) with
lazy file creation (``delay=True``) and POSIX file-locking so multi-worker
containers (Gunicorn / Celery prefork) rotate cleanly without corrupting files.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import re
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows
    fcntl = None

DEFAULT_LOG_MAX_BYTES = 4 * 1024 * 1024  # 4 MB
DEFAULT_LOG_BACKUP_COUNT = 10

MUNICIPALITY_LOGGER = "para_backend.municipality"
MUNICIPALITY_ACCESS_LOGGER = "para_backend.municipality.access"
MUNICIPALITY_ERROR_LOGGER = "para_backend.municipality.error"

_SENSITIVE_KEY_TOKENS = (
    "authorization",
    "api_key",
    "apikey",
    "token",
    "password",
    "passwd",
    "secret",
    "cookie",
    "aes_key",
    "aes_iv",
    "encryption_key",
    "encryption_iv",
    "encrypted_data",
    "fernet",
    "grant_type",
)
_INLINE_SECRET_RE = re.compile(
    r"(?i)\b(Api-Key|Bearer|Basic)\s+[A-Za-z0-9._\-+/=]+"
)


def redact_text(text: str) -> str:
    """Strip inline auth header secrets such as ``Api-Key <token>`` from text."""
    return _INLINE_SECRET_RE.sub(r"\1 [REDACTED]", text)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(token in lowered for token in _SENSITIVE_KEY_TOKENS)


def sanitize_context(context: dict[str, Any] | None) -> dict[str, Any]:
    """Return a shallow copy of ``context`` with sensitive keys and tokens redacted."""
    if not context:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in context.items():
        if _is_sensitive_key(str(key)):
            cleaned[key] = "[REDACTED]"
        elif isinstance(value, str):
            cleaned[key] = redact_text(value)
        else:
            cleaned[key] = value
    return cleaned


def _format_scalar(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value).replace("\r", "\\r").replace("\n", "\\n")
    if text == "" or any(ch.isspace() or ch in '="' for ch in text):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def format_kv(context: dict[str, Any]) -> str:
    """Format key-value context fields into a compact, readable ``k=v`` string."""
    parts = []
    for key, value in sanitize_context(context).items():
        if value is None:
            continue
        parts.append(f"{key}={_format_scalar(value)}")
    return " ".join(parts)


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    *,
    exc_info: Any = False,
    **context: Any,
) -> None:
    """
    Clean helper for emitting structured, readable log entries.

    Example::

        log_event(
            access_logger,
            logging.INFO,
            "OK",
            device="SAPA:136",
            status=200,
            latency_ms=118,
            url="https://municipality-aqms.shiraz.ir/aqs/SAPA/",
        )
    """
    logger.log(
        level,
        event,
        exc_info=exc_info,
        extra={"log_context": context},
    )


class ExactLevelFilter(logging.Filter):
    """Allow only log records matching an exact logging level (e.g. INFO only)."""

    def __init__(self, level: int | str):
        super().__init__()
        if isinstance(level, str):
            self.level = getattr(logging, level.upper())
        else:
            self.level = int(level)

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno == self.level


class ReadableFormatter(logging.Formatter):
    """
    Human-readable, single-line structured formatter.

    Standard mode (service logs)::

        2026-12-20 11:45:12.345 | ERROR   | api_ingestion | para_backend.views | message | key=val

    Compact mode (dedicated domain logs like ``municipality_shrz``)::

        2026-12-20 11:45:12.345 | INFO    | OK | device=SAPA:136 status=200 latency_ms=118
    """

    def __init__(self, *, service_name: str = "app", compact: bool = False):
        super().__init__()
        self.service_name = service_name
        self.compact = compact

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:
        dt = datetime.fromtimestamp(record.created).astimezone()
        return dt.strftime("%Y-%m-%d %H:%M:%S.") + f"{int(record.msecs):03d}"

    def format(self, record: logging.LogRecord) -> str:
        ts = self.formatTime(record)
        level = f"{record.levelname:<8}"
        message = redact_text(record.getMessage())
        context = getattr(record, "log_context", None)
        kv = format_kv(context) if isinstance(context, dict) else ""

        if self.compact:
            line = f"{ts} | {level} | {message}"
        else:
            line = f"{ts} | {level} | {self.service_name} | {record.name} | {message}"

        if kv:
            line = f"{line} | {kv}"

        if record.exc_info:
            exc_text = self.formatException(record.exc_info)
            line = f"{line}\n{redact_text(exc_text)}"
        elif record.stack_info:
            line = f"{line}\n{redact_text(self.formatStack(record.stack_info))}"
        return line


class JsonFormatter(logging.Formatter):
    """Single-line JSON formatter suitable for Grafana Loki / Promtail ingestion."""

    def __init__(self, *, service_name: str = "app", compact: bool = False):
        super().__init__()
        self.service_name = service_name
        self.compact = compact

    def format(self, record: logging.LogRecord) -> str:
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc).astimezone()
        payload: dict[str, Any] = {
            "timestamp": dt.isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        context = getattr(record, "log_context", None)
        if isinstance(context, dict):
            payload.update(sanitize_context(context))
        if record.exc_info:
            payload["traceback"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False, default=str)


class SafeRotatingFileHandler(RotatingFileHandler):
    """
    Size-limited ``RotatingFileHandler`` that:
    - Creates parent directories lazily when the first record is written.
    - Uses POSIX ``fcntl.flock`` + inode checks so multi-process containers
      (Gunicorn / Celery prefork) do not corrupt or drop logs during rotation.
    - Handles Windows file-lock contention gracefully in local development.
    """

    def __init__(
        self,
        filename: str,
        mode: str = "a",
        maxBytes: int = DEFAULT_LOG_MAX_BYTES,
        backupCount: int = DEFAULT_LOG_BACKUP_COUNT,
        encoding: str | None = "utf-8",
        delay: bool = True,
        errors: str | None = None,
    ):
        self._lock_path = f"{filename}.lock"
        self._opened_inode: int | None = None
        super().__init__(
            filename=filename,
            mode=mode,
            maxBytes=maxBytes,
            backupCount=backupCount,
            encoding=encoding,
            delay=delay,
            errors=errors,
        )

    def _ensure_parent_dir(self) -> None:
        parent = os.path.dirname(self.baseFilename)
        if parent:
            os.makedirs(parent, exist_ok=True)

    def _open(self):
        self._ensure_parent_dir()
        stream = super()._open()
        try:
            self._opened_inode = os.fstat(stream.fileno()).st_ino
        except OSError:
            self._opened_inode = None
        return stream

    def _reopen_if_rotated_externally(self) -> None:
        if self.stream is None or self._opened_inode is None:
            return
        try:
            current_inode = os.stat(self.baseFilename).st_ino
        except FileNotFoundError:
            current_inode = None
        except OSError:
            return
        if current_inode != self._opened_inode:
            try:
                self.stream.close()
            finally:
                self.stream = self._open()

    def emit(self, record: logging.LogRecord) -> None:
        self._reopen_if_rotated_externally()
        super().emit(record)

    def doRollover(self) -> None:
        if fcntl is None:
            try:
                super().doRollover()
            except PermissionError:
                # Another Windows process holds the handle; keep writing instead of crashing.
                if self.stream is None:
                    self.stream = self._open()
            return

        self._ensure_parent_dir()
        with open(self._lock_path, "a+", encoding="utf-8") as lock_file:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                # Re-check under the lock in case a sibling worker just rotated.
                self._reopen_if_rotated_externally()
                if self.maxBytes > 0 and os.path.exists(self.baseFilename):
                    if os.path.getsize(self.baseFilename) < self.maxBytes:
                        return
                super().doRollover()
                if self.stream is not None:
                    self._opened_inode = os.fstat(self.stream.fileno()).st_ino
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _rotating_file_handler(
    *,
    filename: str,
    level: str,
    formatter: str,
    max_bytes: int,
    backup_count: int,
    filters: list[str] | None = None,
) -> dict[str, Any]:
    handler: dict[str, Any] = {
        "level": level,
        "class": "para_backend.logging_config.SafeRotatingFileHandler",
        "formatter": formatter,
        "filename": filename,
        "maxBytes": max_bytes,
        "backupCount": backup_count,
        "encoding": "utf-8",
        "delay": True,
    }
    if filters:
        handler["filters"] = filters
    return handler


def build_logging_config(
    *,
    log_dir: str,
    service_name: str,
    debug: bool = False,
    log_format: str = "readable",
    max_bytes: int = DEFAULT_LOG_MAX_BYTES,
    backup_count: int = DEFAULT_LOG_BACKUP_COUNT,
    municipality_max_bytes: int | None = None,
    municipality_backup_count: int | None = None,
    log_to_file: bool = True,
    log_to_console: bool = True,
    log_sql: bool = False,
    include_municipality: bool = True,
) -> dict[str, Any]:
    """
    Build a Django ``LOGGING`` dictionary with per-container log directories,
    level-separated files, and dedicated ``municipality_shrz`` logs.
    """
    formatter_cls = (
        "para_backend.logging_config.JsonFormatter"
        if log_format.lower() == "json"
        else "para_backend.logging_config.ReadableFormatter"
    )

    muni_max_bytes = municipality_max_bytes or max_bytes
    muni_backup_count = (
        municipality_backup_count
        if municipality_backup_count is not None
        else backup_count
    )

    service_dir = os.path.join(log_dir, service_name)
    muni_dir = os.path.join(log_dir, "municipality_shrz")

    filters: dict[str, Any] = {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
        "exact_debug": {
            "()": "para_backend.logging_config.ExactLevelFilter",
            "level": "DEBUG",
        },
        "exact_info": {
            "()": "para_backend.logging_config.ExactLevelFilter",
            "level": "INFO",
        },
        "exact_warning": {
            "()": "para_backend.logging_config.ExactLevelFilter",
            "level": "WARNING",
        },
    }

    formatters: dict[str, Any] = {
        "standard": {
            "()": formatter_cls,
            "service_name": service_name,
            "compact": False,
        },
        "municipality": {
            "()": formatter_cls,
            "service_name": "municipality_shrz",
            "compact": True,
        },
    }

    handlers: dict[str, Any] = {
        "null": {"class": "logging.NullHandler"},
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "django.utils.log.AdminEmailHandler",
        },
    }

    service_handlers: list[str] = []
    muni_access_handlers: list[str] = []
    muni_error_handlers: list[str] = []

    if log_to_console:
        handlers["console"] = {
            "level": "DEBUG" if debug else "INFO",
            "class": "logging.StreamHandler",
            "formatter": "standard",
        }
        handlers["municipality_console"] = {
            "level": "INFO",
            "class": "logging.StreamHandler",
            "formatter": "municipality",
        }
        service_handlers.append("console")
        muni_access_handlers.append("municipality_console")
        muni_error_handlers.append("municipality_console")

    if log_to_file:
        if debug:
            handlers["service_debug_file"] = _rotating_file_handler(
                filename=os.path.join(service_dir, "debug.log"),
                level="DEBUG",
                formatter="standard",
                max_bytes=max_bytes,
                backup_count=backup_count,
                filters=["exact_debug"],
            )
            service_handlers.append("service_debug_file")

        handlers["service_info_file"] = _rotating_file_handler(
            filename=os.path.join(service_dir, "info.log"),
            level="INFO",
            formatter="standard",
            max_bytes=max_bytes,
            backup_count=backup_count,
            filters=["exact_info"],
        )
        handlers["service_warning_file"] = _rotating_file_handler(
            filename=os.path.join(service_dir, "warning.log"),
            level="WARNING",
            formatter="standard",
            max_bytes=max_bytes,
            backup_count=backup_count,
            filters=["exact_warning"],
        )
        handlers["service_error_file"] = _rotating_file_handler(
            filename=os.path.join(service_dir, "error.log"),
            level="ERROR",
            formatter="standard",
            max_bytes=max_bytes,
            backup_count=backup_count,
        )
        service_handlers.extend(
            ["service_info_file", "service_warning_file", "service_error_file"]
        )

        if include_municipality:
            handlers["municipality_access_file"] = _rotating_file_handler(
                filename=os.path.join(muni_dir, "access.log"),
                level="INFO",
                formatter="municipality",
                max_bytes=muni_max_bytes,
                backup_count=muni_backup_count,
            )
            handlers["municipality_error_file"] = _rotating_file_handler(
                filename=os.path.join(muni_dir, "error.log"),
                level="WARNING",
                formatter="municipality",
                max_bytes=muni_max_bytes,
                backup_count=muni_backup_count,
            )
            muni_access_handlers.append("municipality_access_file")
            muni_error_handlers.append("municipality_error_file")

    if not service_handlers:
        service_handlers = ["null"]
    if not muni_access_handlers:
        muni_access_handlers = ["null"]
    if not muni_error_handlers:
        muni_error_handlers = ["null"]

    loggers: dict[str, Any] = {
        "django": {
            "handlers": service_handlers,
            "level": "INFO" if debug else "WARNING",
            "propagate": False,
        },
        "django.request": {
            "handlers": [*service_handlers, "mail_admins"],
            "level": "WARNING" if debug else "ERROR",
            "propagate": False,
        },
        "django.security": {
            "handlers": service_handlers,
            "level": "WARNING",
            "propagate": False,
        },
        "django.db.backends": {
            "handlers": service_handlers,
            "level": "DEBUG" if (debug and log_sql) else "WARNING",
            "propagate": False,
        },
        "para_backend": {
            "handlers": service_handlers,
            "level": "DEBUG" if debug else "INFO",
            "propagate": False,
        },
        MUNICIPALITY_LOGGER: {
            "handlers": muni_error_handlers,
            "level": "WARNING",
            "propagate": False,
        },
        MUNICIPALITY_ACCESS_LOGGER: {
            "handlers": muni_access_handlers,
            "level": "INFO",
            "propagate": False,
        },
        MUNICIPALITY_ERROR_LOGGER: {
            "handlers": muni_error_handlers,
            "level": "WARNING",
            "propagate": False,
        },
        "celery": {
            "handlers": service_handlers,
            "level": "INFO",
            "propagate": False,
        },
        "gunicorn.error": {
            "handlers": service_handlers,
            "level": "INFO",
            "propagate": False,
        },
        "gunicorn.access": {
            "handlers": service_handlers,
            "level": "INFO",
            "propagate": False,
        },
    }

    return {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": filters,
        "formatters": formatters,
        "handlers": handlers,
        "loggers": loggers,
    }
