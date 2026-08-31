"""精选变动 / 定时早报后，异步触发企微巡检推送。

- 不阻塞请求路径（asyncio.create_task + 线程池）
- 同 reason 冷却期内去重，避免短时间连刷
- WECOM_WEBHOOK_URL 未配置时跳过
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from pathlib import Path

_log = logging.getLogger("smoke.notify")

_SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

# reason 前缀 → 最近推送时间
_last_notify_at: dict[str, float] = {}


def _cooldown_seconds() -> int:
    try:
        return max(15, int(os.getenv("SMOKE_NOTIFY_COOLDOWN_SECONDS", "45") or "45"))
    except ValueError:
        return 45


def _local_base_url() -> str:
    """服务进程内巡检始终打本机监听端口，避免误用宿主机 SMOKE_BASE_URL=8010。"""
    port = (os.getenv("PORT") or "8000").strip() or "8000"
    return f"http://127.0.0.1:{port}"


def _enabled(*, daily: bool = False) -> bool:
    if not (os.getenv("WECOM_WEBHOOK_URL") or "").strip():
        return False
    notifier = (os.getenv("SMOKE_NOTIFIER") or "wecom").strip().lower()
    if notifier != "wecom":
        return False
    if daily:
        flag = (os.getenv("SMOKE_DAILY_PUSH") or "true").strip().lower()
        return flag not in {"0", "false", "no", "off"}
    flag = (os.getenv("SMOKE_NOTIFY_ON_EVENT") or "true").strip().lower()
    return flag not in {"0", "false", "no", "off"}


def _reason_key(reason: str) -> str:
    text = (reason or "").strip()
    if text.startswith("定时早报") or text.startswith("定时巡检"):
        return "scheduled_daily"
    if text.startswith("精选"):
        return "featured"
    return text or "other"


async def _run_notify(reason: str) -> None:
    from fastapi.concurrency import run_in_threadpool

    try:
        await run_in_threadpool(_run_notify_sync, reason)
    except Exception as exc:
        _log.warning("事件推送失败 reason=%s err=%s", reason, exc)


def _run_notify_sync(reason: str) -> None:
    """同步执行推送（线程池 / 后台线程共用）。"""
    # 定时早报 / 人工定稿 → 推内容摘要（Top8 + 科技4）；其余仍推巡检报告
    if reason.startswith("定时早报") or reason.startswith("精选更新"):
        from daily_smoke import run_daily_content_push

        run_daily_content_push(
            base_url=_local_base_url(),
            daily_url=_daily_url(),
        )
        return

    from daily_smoke import run_smoke_report

    run_smoke_report(
        reason=reason,
        push=True,
        base_url=_local_base_url(),
    )


def _daily_url() -> str:
    """对外可访问的 /daily 页地址，用于图文卡片点击跳转。"""
    return (os.getenv("SMOKE_DAILY_URL") or "").strip()


def schedule_smoke_notify(reason: str) -> bool:
    """精选内容变动等事件触发；后台推送，失败只打日志。返回是否已调度。"""
    if not _enabled(daily=False):
        return False
    return _schedule_notify(reason)


def schedule_smoke_daily_push() -> bool:
    """每天固定时刻推送日报（默认北京时间 08:30）。返回是否已调度。"""
    if not _enabled(daily=True):
        return False
    from settings import get_daily_smoke_push_time

    hour, minute = get_daily_smoke_push_time()
    return _schedule_notify(f"定时早报（{hour:02d}:{minute:02d}）")


def _schedule_notify(reason: str) -> bool:
    reason = (reason or "事件触发").strip()
    key = _reason_key(reason)
    now = time.time()
    cooldown = _cooldown_seconds()
    last = _last_notify_at.get(key, 0)
    if now - last < cooldown:
        _log.info(
            "跳过推送（冷却 %ss 内） reason=%s key=%s",
            cooldown,
            reason,
            key,
        )
        return False
    _last_notify_at[key] = now
    _log.info("调度企微巡检推送 reason=%s", reason)

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        # 同步上下文（如 save_featured_store 在线程池）：开后台线程跑
        import threading

        def _bg():
            try:
                _run_notify_sync(reason)
            except Exception as exc:
                _log.warning("同步上下文推送失败 reason=%s err=%s", reason, exc)

        threading.Thread(target=_bg, name="smoke-notify", daemon=True).start()
        return True

    loop.create_task(_run_notify(reason))
    return True
