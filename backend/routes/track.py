"""
埋点路由 — 接收前端匿名点击事件
POST /api/track   {events:[{event,section,task,source_url,title,content,content_date,extra}, ...]}
公开接口（daily 页未登录），吞掉所有异常，绝不影响页面。
"""
import logging
import time
from collections import defaultdict
from threading import Lock

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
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


class TrackEvent(BaseModel):
    event: str = ""
    session_id: str = ""
    section: str = ""
    task: str = ""
    source_url: str = ""
    title: str = ""
    content: str = ""
    content_date: str = ""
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
    valid = [ev for ev in events if ev.event in _TRACK_EVENTS]
    if not valid:
        return {"ok": True}

    key = _client_key(request, valid[0].session_id)
    if not _allow_rate(key, len(valid)):
        _log.warning("track rate-limited key=%s n=%s", key, len(valid))
        return {"ok": True}

    for ev in valid:
        try:
            await run_in_threadpool(
                insert_event,
                {
                    "event": ev.event,
                    "session_id": ev.session_id,
                    "section": ev.section,
                    "task": ev.task,
                    "source_url": ev.source_url,
                    "title": ev.title,
                    "content": ev.content,
                    "content_date": ev.content_date,
                    "extra": ev.extra if isinstance(ev.extra, dict) else {},
                },
            )
        except Exception as exc:  # noqa: BLE001 - 埋点不能影响页面
            _log.warning("track insert failed: %s", exc)
    return {"ok": True}
