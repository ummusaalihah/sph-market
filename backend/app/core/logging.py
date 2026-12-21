import json
import logging
import re
import traceback
from datetime import UTC, datetime
from pathlib import Path


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in (
            "request_id",
            "message_id",
            "delivery_status",
            "transition",
            "method",
            "path",
            "status_code",
            "duration_ms",
            "error_code",
            "exception_class",
            "sqlstate",
            "frames",
            "mode",
            "enabled",
            "operation",
            "processed",
            "consecutive_failures",
        ):
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        return json.dumps(payload, default=str)


def configure_logging() -> None:
    # Provider URLs may contain payment references or private query strings.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    if not any(
        isinstance(existing.formatter, JsonFormatter) for existing in root.handlers
    ):
        root.addHandler(handler)
    if root.level > logging.INFO:
        root.setLevel(logging.INFO)


def unexpected_context(request_id, exc):
    # Never format the exception message, SQL parameters, source or locals.
    frames = traceback.extract_tb(exc.__traceback__)
    relevant = [frame for frame in frames[:-12] if "/app/" in frame.filename][-8:]
    sqlstate = getattr(getattr(exc, "orig", None), "sqlstate", None)
    context = {
        "request_id": request_id,
        "exception_class": type(exc).__name__,
        "frames": [
            f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
            for frame in relevant + frames[-12:]
        ],
    }
    if isinstance(sqlstate, str) and re.fullmatch(r"[A-Z0-9]{5}", sqlstate):
        context["sqlstate"] = sqlstate
    return context
