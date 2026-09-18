"""晨间星闻埋点路由。

兼容旧匿名事件 ``event``，同时接收 V1.0 标准字段 ``event_name``。
公开接口必须吞掉存储异常，不能影响日报页面。
"""
import logging
import time
from collections import defaultdict
from threading import Lock

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from db import _TRACK_EVENTS, insert_event

router = APIRouter(prefix="/api/track", tags=["埋点"])
_log = logging.getLogger("track")

_MAX_EVENTS = 20
# 简单滑动窗口限流：同一 session/IP 每分钟最多 N 条事件（防刷库）
_RATE_LIMIT_PER_MIN = 60
_RATE_WINDOW_SEC = 60
_rate_lock = Lock()
_rate_buckets: dict[str, list[float]] = defaultdict(list)
_metrics_lock = Lock()
_metrics = defaultdict(int)


def _inc(name: str, value: int = 1) -> None:
    with _metrics_lock:
        _metrics[name] += value


class TrackEvent(BaseModel):
    event: str = ""
    event_id: str = ""
    event_name: str = ""
    schema_version: str = "1.0"
    event_time: str = ""
    user_id: str = ""
    user_name: str = ""
    user_code: str = ""
    department_id: str = ""
    user_role: str = ""
    session_id: str = ""
    page_id: str = ""
    page_instance_id: str = ""
    entry_channel: str = ""
    news_date: str = ""
    env: str = ""
    client_type: str = ""
    section: str = ""
    section_id: str = ""
    task: str = ""
    source_url: str = ""
    title: str = ""
    content: str = ""
    content_date: str = ""
    content_id: str = ""
    position: int | None = None
    detail_load_status: str = ""
    content_title: str = ""
    content_keywords: str = ""
    content_body: str = ""
    close_type: str = ""
    from_section_id: str = ""
    to_section_id: str = ""
    from_date: str = ""
    to_date: str = ""
    source: str = ""
    outlink_domain: str = ""
    load_status: str = ""
    detail_duration_ms: int | None = None
    page_duration_ms: int | None = None
    push_digest: str = ""
    section_counts: str = ""
    extra: dict = Field(default_factory=dict)


class TrackBatch(BaseModel):
    events: list[TrackEvent] = Field(default_factory=list)


def _client_key(request: Request, session_id: str) -> str:
    sid = (session_id or "").strip()[:64]
    if sid:
        return f"s:{sid}"
    ip = (request.client.host if request.client else "") or "unknown"
    return f"ip:{ip}"


def _allow_rate(key: str, n: int) -> bool:
    """返回本批是否允许写入；超额时整批丢弃（仍返回 ok）。"""
    now = time.time()
    with _rate_lock:
        bucket = _rate_buckets[key]
        cutoff = now - _RATE_WINDOW_SEC
        while bucket and bucket[0] < cutoff:
            bucket.pop(0)
        if len(bucket) + n > _RATE_LIMIT_PER_MIN:
            return False
        bucket.extend([now] * n)
        # 防止字典无限膨胀：偶发清理空桶
        if len(_rate_buckets) > 5000:
            stale = [k for k, v in _rate_buckets.items() if not v or v[-1] < cutoff]
            for k in stale[:2000]:
                _rate_buckets.pop(k, None)
        return True


@router.post("")
async def track_events(batch: TrackBatch, request: Request):
    events = (batch.events or [])[:_MAX_EVENTS]
    valid = [ev for ev in events if (ev.event_name or ev.event) in _TRACK_EVENTS]
    _inc("received_total", len(events))
    _inc("invalid_total", len(events) - len(valid))
    if not valid:
        return {"ok": True}

    key = _client_key(request, valid[0].session_id)
    if not _allow_rate(key, len(valid)):
        _inc("rate_limited_total", len(valid))
        _log.warning("track rate-limited key=%s n=%s", key, len(valid))
        return {"ok": True}

    _inc("accepted_total", len(valid))
    for ev in valid:
        try:
            payload = ev.model_dump() if hasattr(ev, "model_dump") else ev.dict()
            inserted = await run_in_threadpool(
                insert_event,
                payload,
            )
            if inserted > 0:
                _inc("stored_total")
            elif inserted < 0:
                _inc("insert_failed_total")
            else:
                _inc("ignored_total")
        except Exception as exc:  # noqa: BLE001 - 埋点不能影响页面
            _inc("insert_failed_total")
            _log.warning("track insert failed: %s", exc)
    return {"ok": True}


@router.get("/metrics", response_class=PlainTextResponse)
async def track_metrics():
    """Prometheus 文本格式，仅暴露低基数健康指标。"""
    from tracking_pg import enabled as tracking_pg_enabled, storage_up

    pg_enabled = tracking_pg_enabled()
    up = await run_in_threadpool(storage_up) if pg_enabled else True
    with _metrics_lock:
        snapshot = dict(_metrics)
    lines = [
        "# HELP morning_tracking_storage_up Tracking storage availability.",
        "# TYPE morning_tracking_storage_up gauge",
        f"morning_tracking_storage_up {1 if up else 0}",
        "# HELP morning_tracking_postgres_enabled Whether PostgreSQL is configured.",
        "# TYPE morning_tracking_postgres_enabled gauge",
        f"morning_tracking_postgres_enabled {1 if pg_enabled else 0}",
    ]
    for key in ("received_total", "accepted_total", "stored_total", "invalid_total", "rate_limited_total", "ignored_total", "insert_failed_total"):
        metric = f"morning_tracking_{key}"
        lines.extend([f"# TYPE {metric} counter", f"{metric} {snapshot.get(key, 0)}"])
    return "\n".join(lines) + "\n"
