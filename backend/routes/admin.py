"""
管理后台路由 — 手动触发晨间星闻行业/政策抓取 → SQLite 数据库
POST /api/admin/scrape/{module}    → 抓取单个模块，写入数据库
POST /api/admin/scrape-all          → 抓取全部模块（LLM 排版后台异步）
POST /api/admin/reformat            → 强制重新 DeepSeek 排版当日行业/政策（故障兜底）
POST /api/admin/publish-all         → 一键发布今天候选
GET  /api/admin/status              → 查看数据库状态
"""
import json
import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from fastapi.concurrency import run_in_threadpool

from db import cleanup_old_events, cleanup_old_items, click_counts_by_urls, insert_items, get_stats, publish_all_today, query_events_aggregate, list_test_events, delete_test_events, get_item_by_url
import hot_store
from settings import get_data_dir, load_config, require_auth, today_local

from routes.scrape import (
    pick_sources,
    fetch_raw_articles,
    deduplicate_by_url,
    enrich_article_content,
    analyze_with_llm,
    filter_recent_articles,
    filter_and_sort,
    resolve_task_type,
)

router = APIRouter(prefix="/api/admin", tags=["晨间星闻管理后台"], dependencies=[Depends(require_auth)])

ROOT = Path(__file__).resolve().parent.parent

LOGISTICS_TASKS = [
    ("logistics-daily",      "行业动态｜物流资讯"),
    ("crossborder-platform", "行业动态｜跨境平台"),
    ("shipping-port",        "行业动态｜航运港口"),
    ("by56-wiki",            "行业动态｜百运百科"),
    ("global-news",          "政策动态｜地缘与国际风险"),
    ("policy-official",      "政策动态｜关税与官方政策"),
]
TASK_LABELS = dict(LOGISTICS_TASKS)

# 各模块时效配置（天数）
MODULE_RECENCY = {"by56-wiki": 2, "policy-official": 14, "global-news": 7}
DEFAULT_RECENCY = 5

# 各模块评分门槛
MODULE_THRESHOLD = {"by56-wiki": 0, "policy-official": 4, "global-news": 4}
DEFAULT_THRESHOLD = 5

# 各模块抓取条数上限
MODULE_LIMIT = {"by56-wiki": 5, "policy-official": 8, "global-news": 8}
DEFAULT_LIMIT = 10


async def _scrape_one(task_type: str, label: str) -> dict:
    """抓取单个模块 → 写入 SQLite"""
    try:
        sources = pick_sources(task_type, [])
        if not sources:
            return {"label": label, "task_type": task_type, "count": 0, "ok": False,
                    "error": "未找到可用来源"}

        raw_articles, fetch_errors = await fetch_raw_articles(sources, limit=MODULE_LIMIT.get(task_type, DEFAULT_LIMIT))
        unique_articles = deduplicate_by_url(raw_articles)
        unique_articles = await enrich_article_content(unique_articles)

        recency = MODULE_RECENCY.get(task_type, DEFAULT_RECENCY)
        unique_articles, _ = filter_recent_articles(unique_articles, recency_days=recency)

        resolved_task = resolve_task_type(task_type)
        candidates, llm_errors, tokens = await run_in_threadpool(
            analyze_with_llm, unique_articles, resolved_task
        )

        threshold = MODULE_THRESHOLD.get(task_type, DEFAULT_THRESHOLD)
        candidates = filter_and_sort(candidates, threshold=threshold)

        # 转换为数据库格式
        items = []
        for c in candidates:
            item = c.model_dump(mode="json") if hasattr(c, 'model_dump') else dict(c)
            items.append({
                "title": item.get("title", ""),
                "source_name": item.get("source_name", item.get("source_id", "")),
                "source_url": item.get("source_url", item.get("url", "")),
                "summary": item.get("ai_summary", ""),
                "analysis": item.get("ai_analysis", ""),
                "body_text": item.get("body_text", ""),
                "ai_score": item.get("ai_score", 5.0),
                "ai_tags": item.get("ai_tags", []),
                "task_type": task_type,
            })

        inserted = insert_items(items)

        return {
            "label": label, "task_type": task_type,
            "count": inserted, "total_candidates": len(candidates), "ok": True,
        }
    except Exception as e:
        return {"label": label, "task_type": task_type, "count": 0, "ok": False,
                "error": str(e)}


@router.get("/status")
def admin_status():
    """查看数据库状态"""
    stats = get_stats()
    return {"ok": True, **stats}


@router.post("/scrape/{module}")
async def scrape_module(module: str):
    """抓取单个模块 → 写入数据库"""
    pair = next(((t, l) for t, l in LOGISTICS_TASKS if t == module), None)
    if not pair:
        return {"ok": False, "error": f"未知模块: {module}"}
    result = await _scrape_one(*pair)
    return {
        "ok": result["ok"],
        "module": module,
        "count": result["count"],
        "total_candidates": result.get("total_candidates", 0),
    }


@router.post("/scrape-all")
async def scrape_all():
    """抓取全部模块 → 写入数据库"""
    results = []
    for task_type, label in LOGISTICS_TASKS:
        r = await _scrape_one(task_type, label)
        results.append(r)
        await asyncio.sleep(1)

    total = sum(r["count"] for r in results)
    # 抓取入库后，LLM 排版走后台非阻塞，避免管理端请求长时间挂起
    try:
        from routes.briefing import _schedule_featured_auto_format
        from settings import today_local

        _schedule_featured_auto_format(today_local(), "admin_scrape_all")
    except Exception:
        pass
    return {
        "ok": True,
        "total_inserted": total,
        "sources": results,
        "formatting": "scheduled_in_background",
    }


@router.post("/reformat")
async def reformat_ops(force: bool = True, date: str = ""):
    """强制重新 DeepSeek 排版行业/政策条目（DeepSeek 故障窗口兜底）。

    默认 force=True：忽略 llm_formatted_at 标记，对当日行业/政策全量重排。
    精选保持人工定稿优先；未人工定稿时也会重排。
    """
    from featured import auto_format_featured
    from ops_format import auto_format_ops_items
    from settings import resolve_query_date

    day = resolve_query_date(date)
    featured_meta = await run_in_threadpool(auto_format_featured, day, force=True)
    ops_meta = await run_in_threadpool(auto_format_ops_items, day, force=force)
    return {
        "ok": True,
        "date": day,
        "featured": {
            "source": featured_meta.get("source"),
            "total": len(featured_meta.get("items") or []),
            "skipped": featured_meta.get("skipped"),
            "skip_reason": featured_meta.get("skip_reason"),
        },
        "ops_format": {
            "processed": ops_meta.get("processed", 0),
            "ok": ops_meta.get("ok", 0),
            "failed": ops_meta.get("failed", 0),
            "skipped": ops_meta.get("skipped"),
            "skip_reason": ops_meta.get("skip_reason"),
        },
    }


@router.post("/publish-all")
def publish_all():
    """一键发布今天所有候选"""
    count = publish_all_today()
    return {"ok": True, "published": count}


@router.post("/push-daily")
async def push_daily(daily_url: str = "", _user: str | None = Depends(require_auth)):
    """手动触发每日内容推送（摘要 markdown + 图文卡片 news）。

    daily_url: 图文卡片点击跳转地址，默认读 SMOKE_DAILY_URL 环境变量。
    """
    import os
    import sys
    from pathlib import Path

    _scripts = Path(__file__).resolve().parent.parent.parent / "scripts"
    if str(_scripts) not in sys.path:
        sys.path.insert(0, str(_scripts))
    from daily_smoke import run_daily_content_push

    port = (os.getenv("PORT") or "8000").strip() or "8000"
    base = f"http://127.0.0.1:{port}"
    url = (daily_url or os.getenv("SMOKE_DAILY_URL") or "").strip()
    summary = await run_in_threadpool(run_daily_content_push, base_url=base, daily_url=url, push=True)
    return {"ok": summary.get("pushed", False), **summary}


@router.post("/clear-drafts")
def clear_drafts(days: int = 7):
    """清理 N 天前的旧草稿文件"""
    drafts_dir = ROOT / "data" / "drafts"
    if not drafts_dir.exists():
        return {"ok": True, "deleted": 0}
    cutoff = time.time() - days * 86400
    deleted = 0
    for f in drafts_dir.glob("*.json"):
        if f.name.endswith("_latest.json"):
            continue
        if f.stat().st_mtime < cutoff:
            f.unlink()
            deleted += 1
    return {"ok": True, "deleted": deleted}


@router.post("/cleanup-old-items")
def cleanup_items(days: int = 90):
    """清理 N 天前的 SQLite 历史记录（items + events）。"""
    days = max(7, int(days or 90))
    deleted_items = cleanup_old_items(days)
    deleted_events = cleanup_old_events(days)
    return {
        "ok": True,
        "deleted": deleted_items,
        "deleted_items": deleted_items,
        "deleted_events": deleted_events,
        "days": days,
    }


@router.get("/cleanup-test-events")
def cleanup_test_events_preview():
    """dry-run：列出 weeks.db.events 与 hot.db 中命中测试黑名单的脏数据，不删除。"""
    events = list_test_events()
    hot = hot_store.list_test_hot_items()
    return {
        "ok": True,
        "dry_run": True,
        "events": events,
        "hot_items": hot,
        "events_count": len(events),
        "hot_items_count": len(hot),
    }


@router.post("/cleanup-test-events")
def cleanup_test_events_apply():
    """正式执行：删除 weeks.db.events 与 hot.db 中命中测试黑名单的脏数据。"""
    deleted_events = delete_test_events()
    deleted_hot = hot_store.delete_test_hot_items()
    return {
        "ok": True,
        "dry_run": False,
        "deleted_events": deleted_events,
        "deleted_hot_items": deleted_hot,
    }


def _weight_suggestions(agg: dict) -> dict:
    """根据点击聚合与当前 featured.weights.json，给出人工调权建议（不写文件）。

    小样本保护：clicks < 10 的源/任务不给出建议，避免噪声下调。
    """
    weights = load_config("featured.weights.json", {}) or {}
    source_boost = weights.get("source_boost", {}) or {}
    task_boost = weights.get("task_boost", {}) or {}
    min_clicks = 10

    def _rank_deltas(items: list[dict], key: str) -> list[dict]:
        items = [it for it in items if it.get("clicks", 0) >= min_clicks]
        if not items:
            return []
        clicks = [it["clicks"] for it in items]
        max_c = max(clicks) or 1
        out = []
        for it in items:
            cur = int(it.get("current", 0))
            ratio = it["clicks"] / max_c
            if ratio >= 0.66:
                delta = 3
            elif ratio >= 0.33:
                delta = 1
            else:
                # 小样本下只提示上调；下调需达到绝对点击门槛且相对明显偏低
                delta = -2 if it["clicks"] >= max(min_clicks * 2, 20) else 0
            if delta == 0:
                continue
            suggested = max(0, min(30, cur + delta))
            if suggested == cur:
                continue
            out.append({
                key: it[key],
                "clicks": it["clicks"],
                "current": cur,
                "suggested": suggested,
                "delta": suggested - cur,
            })
        return out

    src_items = [
        {"domain": s["domain"], "clicks": s["clicks"], "current": source_boost.get(s["domain"], 0)}
        for s in agg.get("ctr_by_source", [])
        if s.get("domain") and s["domain"] != "(unknown)"
    ]
    task_items = [
        {"task": t["task"], "clicks": t["clicks"], "current": task_boost.get(t["task"], 0)}
        for t in agg.get("ctr_by_task", [])
    ]
    return {
        "source_boost": _rank_deltas(src_items, "domain"),
        "task_boost": _rank_deltas(task_items, "task"),
        "min_clicks": min_clicks,
    }


@router.get("/analytics")
async def analytics(days: int = 7):
    """点击埋点聚合 + 调权建议（供埋点分析模块页）。

    同时把达到热度门槛的条目沉淀到独立 hot.db 做历史分析。
    """
    days = max(1, min(int(days or 7), 90))
    agg = await run_in_threadpool(query_events_aggregate, days)
    agg["weight_suggestions"] = _weight_suggestions(agg)
    agg["hot_threshold"] = hot_store.HOT_ITEM_MIN_CLICKS
    # 热门入库：窗口内 clicks >= 门槛的 top_items
    await run_in_threadpool(_persist_hot_items, agg.get("top_items", []))
    return {"ok": True, **agg}


def _persist_hot_items(top_items: list[dict]) -> None:
    if not top_items:
        return
    today_str = today_local()
    from db import is_test_source_url

    hot = [
        it for it in top_items
        if it.get("clicks", 0) >= hot_store.HOT_ITEM_MIN_CLICKS
        and not is_test_source_url(it.get("url", ""))
    ]
    if not hot:
        return
    counts = click_counts_by_urls([it["url"] for it in hot], today_str)
    for it in hot:
        c = counts.get(it["url"], {"total": it["clicks"], "today": it["clicks"]})
        try:
            hot_store.upsert_hot_item(
                source_url=it["url"],
                title=it.get("title", ""),
                content=it.get("content", ""),
                section=it.get("section", ""),
                task=it.get("task", ""),
                source_name=it.get("source_name", ""),
                total_clicks=c["total"],
                today_clicks=c["today"],
                today_str=today_str,
            )
        except Exception:
            pass


@router.get("/hot-items")
async def hot_items(limit: int = 50, section: str = ""):
    """历史热门条目（独立 hot.db 累计汇总）。"""
    items = await run_in_threadpool(hot_store.list_hot_items, limit, section)
    sections = await run_in_threadpool(hot_store.hot_sections)
    return {"ok": True, "items": items, "sections": sections, "threshold": hot_store.HOT_ITEM_MIN_CLICKS}


@router.get("/hot-trend")
async def hot_trend(url: str, days: int = 30):
    """单个热门条目的每日点击趋势（独立 hot.db 历史快照）。"""
    if not url:
        return {"ok": True, "trend": []}
    trend = await run_in_threadpool(hot_store.hot_item_trend, url, days)
    return {"ok": True, "url": url, "trend": trend}


@router.get("/item-detail")
async def item_detail(url: str):
    """按 source_url 查 items 表完整字段，供埋点分析详情浮层跳转用。"""
    item = await run_in_threadpool(get_item_by_url, url)
    if not item:
        return {"ok": False, "found": False, "error": "未找到对应条目（可能已清理或为测试数据）"}
    return {"ok": True, "found": True, "item": item}
