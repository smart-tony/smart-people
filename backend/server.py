"""
晨间星闻 后端服务
启动: cd backend && uvicorn server:app --host 0.0.0.0 --port 8000
访问: http://localhost:8000/daily
"""
import os
import sys
import ipaddress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from urllib.parse import urlparse

BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
# scripts/ 里有 daily_smoke / smoke_checks / notifiers，早报推送循环要用
_SCRIPTS_DIR = BACKEND_DIR.parent / "scripts"
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from fastapi import FastAPI
from fastapi import Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from routes.llm import router as llm_router
from routes.scrape import router as scrape_router
from routes.briefing import router as briefing_router
from routes.admin import router as admin_router
from routes.track import router as track_router
from settings import get_cors_origins, load_llm_config, require_auth, today_local
from settings import (
    get_app_tz,
    seconds_until_next_refresh,
    seconds_until_next_daily_smoke_push,
    should_catch_up_daily_smoke_push,
)

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
STATIC_DIR = ROOT / "static"
CUSTOMER_BI_WEB = ROOT / "customer_bi" / "web"

app = FastAPI(title="晨间星闻", version="1.0")

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/customer-bi")
def customer_bi_redirect():
    """公网走 8010/域名时补尾斜杠，保证相对路径 data/customers.json 可解析。"""
    return RedirectResponse(url="/customer-bi/", status_code=302)


@app.get("/customer-bi/")
@app.get("/customer-bi/index.html")
def serve_customer_bi_index():
    """首屏 HTML 禁用缓存，避免旧版坏脚本被 304 卡住。"""
    index = CUSTOMER_BI_WEB / "index.html"
    if not index.is_file():
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="customer bi not built")
    return FileResponse(
        index,
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(llm_router)
app.include_router(scrape_router)
app.include_router(briefing_router)
app.include_router(admin_router)
app.include_router(track_router)


def _env_int(name: str, default: int) -> int:
    value = os.getenv(name, "").strip()
    if not value:
        return default
    try:
        return int(value)
    except ValueError:
        return default


AUTO_REFRESH_TZ = get_app_tz()
LOGISTICS_HEALTH_MAX_AGE_SECONDS = max(3600, _env_int("LOGISTICS_HEALTH_MAX_AGE_SECONDS", 20 * 3600))


@app.on_event("startup")
async def _startup():
    """服务启动：预热缓存 + 启动定时刷新"""
    import asyncio

    async def _warm():
        from routes.briefing import get_briefing, get_logistics
        try:
            await get_briefing(refresh=False)
        except Exception:
            pass
        try:
            await get_logistics(refresh=False)
        except Exception:
            pass

    asyncio.ensure_future(_warm())
    asyncio.ensure_future(_auto_refresh_loop())
    asyncio.ensure_future(_daily_smoke_push_loop())


async def _daily_smoke_push_loop():
    """每天固定时刻推企微日报（默认北京时间 08:30）。

    宽限期补推：若服务在 08:30 前后重启，启动 sleep 后已过点但仍在
    SMOKE_DAILY_PUSH_GRACE_SECONDS（默认 15 分钟）内，仍补推当日早报；
    超过宽限期则等明天，避免下午重启误推「早报」。

    只有精选已定稿且推送成功才标记当天已推；未定稿/失败时短睡重试。
    """
    import asyncio
    import logging
    from fastapi.concurrency import run_in_threadpool
    from daily_smoke import run_daily_content_push, run_daily_admin_push

    log = logging.getLogger("smoke.daily")
    await asyncio.sleep(90)  # 避开启动预热
    last_pushed_day = ""

    # 推送通道：admin=运小星全员分片（正文+带图卡片）；webhook=群机器人 markdown
    push_channel = (os.getenv("DAILY_PUSH_CHANNEL") or "admin").strip().lower()
    admin_scope = (os.getenv("PUBLISH_DAILY_SCOPE") or "all").strip().lower()
    keep_webhook = (os.getenv("PUBLISH_KEEP_WEBHOOK") or "").strip().lower() in ("1", "true", "yes")

    while True:
        now_local = datetime.now(AUTO_REFRESH_TZ)
        today = now_local.strftime("%Y-%m-%d")
        if should_catch_up_daily_smoke_push(now_local, last_pushed_day=last_pushed_day):
            try:
                log.info("固定早报触发 day=%s now=%s channel=%s scope=%s", today, now_local.strftime("%H:%M:%S"), push_channel, admin_scope)
                port = (os.getenv("PORT") or "8000").strip() or "8000"
                base = f"http://127.0.0.1:{port}"
                daily_url = (os.getenv("PUBLISH_DAILY_URL") or os.getenv("SMOKE_DAILY_URL") or "").strip()

                if push_channel == "admin":
                    summary = await run_in_threadpool(
                        run_daily_admin_push, base_url=base, daily_url=daily_url, scope=admin_scope, confirm_prod=True
                    )
                    # 可选：同时保留群机器人
                    if keep_webhook and summary.get("pushed"):
                        try:
                            await run_in_threadpool(
                                run_daily_content_push, base_url=base, daily_url=daily_url, push=True
                            )
                        except Exception as e2:
                            log.warning("群机器人补推失败: %s", e2)
                else:
                    summary = await run_in_threadpool(
                        run_daily_content_push, base_url=base, daily_url=daily_url, push=True
                    )

                if summary.get("pushed"):
                    last_pushed_day = today
                    log.info("固定早报推送成功 day=%s channel=%s", today, push_channel)
                else:
                    log.info("固定早报暂不推（未就绪/失败）day=%s reason=%s", today, summary.get("error", ""))
                    await asyncio.sleep(15)
                    continue
            except Exception as exc:
                log.warning("固定早报调度失败: %s", exc)
                await asyncio.sleep(15)
                continue

        wait_sec = seconds_until_next_daily_smoke_push()
        while wait_sec > 90:
            await asyncio.sleep(min(wait_sec - 30, 3600))
            wait_sec = seconds_until_next_daily_smoke_push()

        if wait_sec > 0:
            await asyncio.sleep(wait_sec)


async def _auto_refresh_loop():
    """后台定时刷新：北京时间固定 08:30 / 10:00 / 14:00，晚上不抓。"""
    import asyncio
    from routes.briefing import _schedule_logistics_refresh

    await asyncio.sleep(60)  # 启动后 60 秒再开始，避免和预热冲突

    while True:
        now_local = datetime.now(AUTO_REFRESH_TZ)
        wait_sec = seconds_until_next_refresh(now_local)
        # 分段睡，避免超长 sleep 难排查；最多每次睡 1 小时
        while wait_sec > 90:
            await asyncio.sleep(min(wait_sec - 30, 3600))
            now_local = datetime.now(AUTO_REFRESH_TZ)
            wait_sec = seconds_until_next_refresh(now_local)

        if wait_sec > 0:
            await asyncio.sleep(wait_sec)

        now_local = datetime.now(AUTO_REFRESH_TZ)
        try:
            _schedule_logistics_refresh(
                f"auto_refresh_schedule:{now_local.strftime('%H:%M')}"
            )
        except Exception:
            pass
        # 同一分钟内不重复触发，再等到下一档
        await asyncio.sleep(60)


@app.get("/api/health")
async def health():
    import time
    from routes.briefing import (
        _cache_logistics,
        _cache_time_logistics,
        _last_logistics_refresh,
        _logistics_refresh_started_at,
        _logistics_refresh_task,
    )

    llm = load_llm_config()
    api_key = llm.get("api_key", "")

    logistics_age = int(time.time() - _cache_time_logistics) if _cache_time_logistics else None
    logistics_items = len(_cache_logistics.get("items", [])) if _cache_logistics else 0
    logistics_healthy = (
        logistics_items > 0
        and logistics_age is not None
        and logistics_age < LOGISTICS_HEALTH_MAX_AGE_SECONDS
    )

    db_today_count = 0
    counts = {}
    try:
        from db import count_by_task
        from fastapi.concurrency import run_in_threadpool
        counts = await run_in_threadpool(count_by_task, today_local())
        db_today_count = sum(counts.values()) if counts else 0
    except Exception:
        pass

    return {
        "status": "ok" if logistics_healthy else "degraded",
        "llm_configured": bool(api_key) and api_key != "***",
        "logistics": {
            "healthy": logistics_healthy,
            "cache_items": logistics_items,
            "cache_age_sec": logistics_age,
            "db_today_items": db_today_count,
            "counts_by_task": counts,
            "refresh_running": bool(_logistics_refresh_task and not _logistics_refresh_task.done()),
            "refresh_age_sec": int(time.time() - _logistics_refresh_started_at) if _logistics_refresh_started_at else None,
            "last_refresh": _last_logistics_refresh,
        },
    }


@app.get("/api/img-proxy")
async def img_proxy(url: str = ""):
    """图片代理：绕过微信等平台的防盗链（去掉 Referer）"""
    if not url or not url.startswith("http"):
        from fastapi.responses import Response
        return Response(status_code=400)
    parsed = urlparse(url)
    hostname = (parsed.hostname or "").strip().lower()
    if parsed.scheme not in {"http", "https"} or not hostname:
        from fastapi.responses import Response
        return Response(status_code=400)
    if hostname in {"localhost", "0.0.0.0"} or hostname.endswith(".local"):
        from fastapi.responses import Response
        return Response(status_code=403)
    try:
        ip = ipaddress.ip_address(hostname)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            from fastapi.responses import Response
            return Response(status_code=403)
    except ValueError:
        pass
    import httpx
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            resp = await client.get(url, headers={
                "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
                "Referer": "",
            })
            resp.raise_for_status()
            ct = resp.headers.get("content-type", "image/jpeg")
            from fastapi.responses import Response
            return Response(content=resp.content, media_type=ct)
    except Exception:
        from fastapi.responses import Response
        return Response(status_code=404)


@app.get("/yunxiaoxing.png")
def serve_mascot():
    for p in _MASCOT_CANDIDATES:
        if p.exists():
            return FileResponse(p, media_type="image/png")
    return FileResponse(STATIC_DIR / "yunxiaoxing.png")


_LOGO_CANDIDATES = [
    STATIC_DIR / "logo.png",
    Path("/Users/z/Desktop/百运网 - LOGO - 全.png"),
    ROOT / "logo.png",
]
_MASCOT_CANDIDATES = [
    STATIC_DIR / "yunxiaoxing.png",
    Path("/Users/z/Desktop/运小星/运小星图片/ChatGPT Image 2026年6月4日 15_42_32.png"),
    ROOT / "yunxiaoxing.png",
]


@app.get("/logo.png")
def serve_logo():
    for p in _LOGO_CANDIDATES:
        if p.exists():
            return FileResponse(p, media_type="image/png")
    svg_path = STATIC_DIR / "logo.svg"
    if svg_path.exists():
        return FileResponse(svg_path, media_type="image/svg+xml")
    return FileResponse(STATIC_DIR / "logo.png")


_NOCACHE = {"Cache-Control": "no-store, no-cache, must-revalidate"}


@app.get("/")
@app.get("/daily")
def serve_daily():
    return FileResponse(ROOT / "daily.html", headers=_NOCACHE)

@app.get("/briefing")
def serve_briefing():
    return RedirectResponse(url="/daily", status_code=302)

@app.get("/all")
def serve_all():
    return FileResponse(ROOT / "all.html", headers=_NOCACHE)

@app.get("/admin")
def serve_admin(_user: str | None = Depends(require_auth)):
    return FileResponse(ROOT / "admin.html", headers=_NOCACHE)

@app.get("/analytics")
def serve_analytics(_user: str | None = Depends(require_auth)):
    return FileResponse(ROOT / "analytics.html", headers=_NOCACHE)


# 仅挂 data/；index 由上方 FileResponse 提供（no-store），避免旧坏脚本被缓存。
_customer_bi_data = CUSTOMER_BI_WEB / "data"
if _customer_bi_data.is_dir():
    app.mount(
        "/customer-bi/data",
        StaticFiles(directory=str(_customer_bi_data)),
        name="customer_bi_data",
    )


if __name__ == "__main__":
    import uvicorn
    from settings import get_server_host, get_server_port
    print(f"\n  晨间星闻")
    print(f"  🌐 http://localhost:8000/daily\n")
    uvicorn.run(app, host=get_server_host(), port=get_server_port(), log_level="info")
