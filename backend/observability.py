# ========================================
# MyLocalAgent v1.12
# Structured Logging / Trace / Metrics
# ========================================

from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock

from backend.runtime_config import (
    PROJECT_ROOT,
    get_runtime_config,
)


_lock = RLock()


def new_trace_id(prefix: str = "run") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:12]}"


def _log_path() -> Path:
    config = get_runtime_config()
    raw_path = config["observability"].get(
        "log_file",
        "data/logs/runtime.jsonl",
    )

    path = Path(raw_path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path

    path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    return path


def _safe_value(value):
    try:
        json.dumps(value, ensure_ascii=False)
        return value
    except (TypeError, ValueError):
        return repr(value)


def log_event(
    event: str,
    *,
    component: str = "runtime",
    trace_id: str | None = None,
    level: str = "INFO",
    status: str | None = None,
    duration_ms: float | None = None,
    details: dict | None = None,
) -> dict:
    config = get_runtime_config()

    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "level": str(level).upper(),
        "event": str(event),
        "component": str(component),
        "trace_id": trace_id,
        "status": status,
        "duration_ms": (
            round(float(duration_ms), 3)
            if duration_ms is not None
            else None
        ),
        "details": {
            str(k): _safe_value(v)
            for k, v in (details or {}).items()
        },
    }

    if not config["observability"].get(
        "enabled",
        True,
    ):
        return record

    line = json.dumps(
        record,
        ensure_ascii=False,
    )

    with _lock:
        with _log_path().open(
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(line + "\n")

    return record


def read_recent_events(
    limit: int | None = None,
) -> list[dict]:
    config = get_runtime_config()

    if limit is None:
        limit = int(
            config["observability"].get(
                "max_recent_events",
                200,
            )
        )

    path = _log_path()
    if not path.exists():
        return []

    try:
        lines = path.read_text(
            encoding="utf-8",
        ).splitlines()
    except OSError:
        return []

    events = []

    for line in lines[-max(1, int(limit)):]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue

    return events


def get_runtime_metrics(
    limit: int = 200,
) -> dict:
    events = read_recent_events(limit)

    durations = [
        float(item["duration_ms"])
        for item in events
        if item.get("duration_ms") is not None
    ]

    errors = [
        item
        for item in events
        if str(item.get("status", "")).lower()
        in {"error", "failed"}
        or str(item.get("level", "")).upper()
        in {"ERROR", "CRITICAL"}
    ]

    by_component: dict[str, int] = {}
    by_event: dict[str, int] = {}

    for item in events:
        component = str(
            item.get("component", "unknown")
        )
        event = str(
            item.get("event", "unknown")
        )

        by_component[component] = (
            by_component.get(component, 0) + 1
        )
        by_event[event] = (
            by_event.get(event, 0) + 1
        )

    avg_duration = (
        sum(durations) / len(durations)
        if durations
        else 0.0
    )

    return {
        "event_count": len(events),
        "error_count": len(errors),
        "average_duration_ms": round(
            avg_duration,
            3,
        ),
        "components": by_component,
        "events": by_event,
        "log_path": str(_log_path()),
    }


class OperationTimer:
    """Small context manager for one structured timing event."""

    def __init__(
        self,
        event: str,
        *,
        component: str,
        trace_id: str | None = None,
        details: dict | None = None,
    ):
        self.event = event
        self.component = component
        self.trace_id = trace_id
        self.details = details or {}
        self.started_at = 0.0

    def __enter__(self):
        self.started_at = time.perf_counter()
        return self

    def __exit__(self, exc_type, exc, tb):
        duration_ms = (
            time.perf_counter() - self.started_at
        ) * 1000

        if exc is None:
            log_event(
                self.event,
                component=self.component,
                trace_id=self.trace_id,
                status="ok",
                duration_ms=duration_ms,
                details=self.details,
            )
            return False

        log_event(
            self.event,
            component=self.component,
            trace_id=self.trace_id,
            level="ERROR",
            status="error",
            duration_ms=duration_ms,
            details={
                **self.details,
                "error": str(exc),
            },
        )
        return False
