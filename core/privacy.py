"""Privacy-safe operational logging for Neuronox. Never persist prompts, replies or comments."""
import json
import logging
import os
import tempfile
import time
from pathlib import Path

ALLOWED_FIELDS = {"event", "t", "safety_level", "emergency", "source_count", "latency_ms", "status"}



class MetadataOnlyFilter(logging.Filter):
    """Redact arbitrary log messages; only explicit allow-listed metadata survives."""
    def filter(self, record):
        metadata = getattr(record, "neuronox_metadata", None)
        if isinstance(metadata, dict):
            record.msg = json.dumps(safe_event("application_event", **metadata), separators=(",", ":"))
            record.args = ()
        elif record.name == "uvicorn.access":
            # Uvicorn's AccessFormatter requires exactly five positional fields.
            # Replace them with harmless constants so query strings, paths and client IPs
            # are not retained while its formatter remains functional.
            record.msg = '%s - "%s %s HTTP/%s" %d'
            record.args = ("[redacted]", "GET", "/", "1.1", 200)
        else:
            record.msg = "[redacted non-metadata log]"
            record.args = ()
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


def install_logging_filter():
    """Attach redaction to handlers already configured by the ASGI server."""
    filt = MetadataOnlyFilter()
    root = logging.getLogger()
    root.addFilter(filt)
    for handler in root.handlers:
        handler.addFilter(filt)
    for logger in list(logging.Logger.manager.loggerDict.values()):
        if isinstance(logger, logging.Logger):
            for handler in logger.handlers:
                handler.addFilter(filt)
    return filt


def safe_event(event, **metadata):
    row = {"event": str(event)[:40], "t": time.time()}
    for key, value in metadata.items():
        if key not in ALLOWED_FIELDS or key == "event":
            continue
        if key == "t":
            if isinstance(value, (int, float)) and 0 <= value <= time.time() + 86400:
                row[key] = value
        elif key in ("safety_level", "status"):
            if isinstance(value, str):
                row[key] = value[:24]
        elif key in ("emergency",):
            if isinstance(value, bool):
                row[key] = value
        elif key in ("source_count", "latency_ms"):
            if isinstance(value, (int, float)) and 0 <= value <= 10_000_000:
                row[key] = value
    return row


def log_event(event, path="logs.jsonl", **metadata):
    row = safe_event(event, **metadata)
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(row, separators=(",", ":")) + "\n")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def sanitize_legacy_logs(path="logs.jsonl"):
    """Replace old raw transcript logs with an allow-listed metadata-only file."""
    p = Path(path)
    if not p.exists():
        return {"found": False, "kept": 0, "discarded": 0}
    kept, discarded = [], 0
    with p.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                old = json.loads(line)
            except Exception:
                discarded += 1
                continue
            event = "legacy_event"
            if old.get("feedback_for"):
                event = "legacy_feedback"
            elif old.get("emergency") is True:
                event = "legacy_emergency"
            safe = safe_event(event, t=old.get("t"), emergency=old.get("emergency"),
                              safety_level=old.get("safety_level"),
                              source_count=len(old.get("sources", [])) if isinstance(old.get("sources"), list) else None)
            kept.append(json.dumps(safe, separators=(",", ":")))
            discarded += 1
    fd, tmp = tempfile.mkstemp(prefix=p.name + ".", dir=str(p.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("\n".join(kept) + ("\n" if kept else ""))
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {"found": True, "kept": len(kept), "discarded": discarded}
