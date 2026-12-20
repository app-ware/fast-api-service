"""JSON log lines with an allowlist of metadata fields.

Only the fields below are ever written, whatever a caller passes in ``extra``. That keeps text,
prompts and model answers out of the logs even if a future call site passes them by mistake.
"""

import json
import logging

ALLOWED_FIELDS = (
    "request_id",
    "stage",
    "field_id",
    "action",
    "language",
    "input_chars",
    "outcome",
    "cost_usd",
    "input_tokens",
    "output_tokens",
    "latency_ms",
    "attempt_latency_ms",
    "requested_model",
    "attempt_model",
    "successful_model",
    "attempt_count",
    "fallback_reason",
    "provider_error_class",
    "error_type",
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "event": _event(record),
        }
        for field in ALLOWED_FIELDS:
            if field in record.__dict__:
                payload[field] = record.__dict__[field]
        return json.dumps(payload, ensure_ascii=False)


def _event(record: logging.LogRecord) -> str:
    """Server messages (uvicorn) are rendered with their arguments: pid, host, port, method, path,
    status. Everything else keeps the bare template, so an argument can never smuggle text in."""
    if record.name == "uvicorn" or record.name.startswith("uvicorn."):
        try:
            return record.getMessage()
        except (TypeError, ValueError):
            return str(record.msg)
    return record.msg if isinstance(record.msg, str) else type(record.msg).__name__


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # httpx logs every request URL at INFO; the provider URL is infrastructure detail, not needed.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers = [handler]
        logging.getLogger(name).propagate = False
