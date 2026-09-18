"""PostgreSQL 埋点存储与聚合。

生产环境配置 ``TRACKING_DATABASE_URL`` 后启用。未配置时由 db.py 使用
SQLite，便于本地开发和隔离测试。配置 PG 后不回落 SQLite，避免双写分叉。
"""
from __future__ import annotations

import os
import re
import threading
from datetime import datetime, timedelta, timezone
from statistics import median
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

_POOL = None
_POOL_LOCK = threading.Lock()
_SCHEMA_READY = False
_SHANGHAI = ZoneInfo("Asia/Shanghai")


def enabled() -> bool:
    return bool((os.getenv("TRACKING_DATABASE_URL") or "").strip())


def _schema() -> str:
    value = (os.getenv("TRACKING_PG_SCHEMA") or "analytics").strip()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", value):
        raise RuntimeError("TRACKING_PG_SCHEMA 只能包含字母、数字和下划线")
    return value


def _pool():
    global _POOL
    if _POOL is not None:
        _ensure_schema()
        return _POOL
    with _POOL_LOCK:
        if _POOL is None:
            try:
                from psycopg_pool import ConnectionPool
            except ImportError as exc:
                raise RuntimeError("已配置 TRACKING_DATABASE_URL，但未安装 psycopg[binary,pool]") from exc
            _POOL = ConnectionPool(
                conninfo=(os.getenv("TRACKING_DATABASE_URL") or "").strip(),
                min_size=1,
                max_size=max(2, int(os.getenv("TRACKING_PG_POOL_MAX") or "8")),
                kwargs={"autocommit": True},
                open=True,
            )
    _ensure_schema()
    return _POOL


def _ensure_schema() -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    schema = _schema()
    with _POOL_LOCK:
        if _SCHEMA_READY:
            return
        with _POOL.connection() as conn:
            conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS "{schema}".events (
                    id BIGSERIAL PRIMARY KEY,
                    event_time TIMESTAMPTZ NOT NULL DEFAULT now(),
                    client_event_time TEXT NOT NULL DEFAULT '',
                    event_id TEXT NOT NULL UNIQUE,
                    event_name TEXT NOT NULL,
                    schema_version TEXT NOT NULL DEFAULT '1.0',
                    session_id TEXT NOT NULL DEFAULT '',
                    event TEXT NOT NULL,
                    user_id TEXT NOT NULL DEFAULT '',
                    user_name TEXT NOT NULL DEFAULT '',
                    user_code TEXT NOT NULL DEFAULT '',
                    department_id TEXT NOT NULL DEFAULT '',
                    user_role TEXT NOT NULL DEFAULT '',
                    page_id TEXT NOT NULL DEFAULT '',
                    page_instance_id TEXT NOT NULL DEFAULT '',
                    entry_channel TEXT NOT NULL DEFAULT '',
                    news_date TEXT NOT NULL DEFAULT '',
                    env TEXT NOT NULL DEFAULT '',
                    client_type TEXT NOT NULL DEFAULT '',
                    section TEXT NOT NULL DEFAULT '',
                    task TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    content TEXT NOT NULL DEFAULT '',
                    content_date TEXT NOT NULL DEFAULT '',
                    content_id TEXT NOT NULL DEFAULT '',
                    section_id TEXT NOT NULL DEFAULT '',
                    position INTEGER,
                    detail_load_status TEXT NOT NULL DEFAULT '',
                    content_title TEXT NOT NULL DEFAULT '',
                    content_keywords TEXT NOT NULL DEFAULT '',
                    content_body TEXT NOT NULL DEFAULT '',
                    close_type TEXT NOT NULL DEFAULT '',
                    from_section_id TEXT NOT NULL DEFAULT '',
                    to_section_id TEXT NOT NULL DEFAULT '',
                    from_date TEXT NOT NULL DEFAULT '',
                    to_date TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT '',
                    outlink_domain TEXT NOT NULL DEFAULT '',
                    load_status TEXT NOT NULL DEFAULT '',
                    detail_duration_ms BIGINT,
                    page_duration_ms BIGINT,
                    push_digest TEXT NOT NULL DEFAULT '',
                    section_counts TEXT NOT NULL DEFAULT '',
                    extra JSONB NOT NULL DEFAULT '{{}}'::jsonb
                )
            """)
            conn.execute(f'CREATE INDEX IF NOT EXISTS idx_events_name_time ON "{schema}".events(event_name, event_time DESC)')
            conn.execute(f'CREATE INDEX IF NOT EXISTS idx_events_user_date ON "{schema}".events(user_id, news_date)')
            conn.execute(f'CREATE INDEX IF NOT EXISTS idx_events_content ON "{schema}".events(content_id)')
            conn.execute(f'CREATE INDEX IF NOT EXISTS idx_events_page ON "{schema}".events(page_id, page_instance_id)')
        _SCHEMA_READY = True


def insert_event(row: dict) -> int:
    pool = _pool()
    schema = _schema()
    columns = list(row)
    placeholders = ["%s"] * len(columns)
    extra_index = columns.index("extra")
    placeholders[extra_index] = "CAST(%s AS jsonb)"
    sql = (
        f'INSERT INTO "{schema}".events ({",".join(columns)}) '
        f'VALUES ({",".join(placeholders)}) ON CONFLICT (event_id) DO NOTHING'
    )
    with pool.connection() as conn:
        cur = conn.execute(sql, [row[col] for col in columns])
        return cur.rowcount or 0


def storage_up() -> bool:
    try:
        with _pool().connection() as conn:
            return bool(conn.execute("SELECT 1").fetchone())
    except Exception:
        return False


def _rows(days: int) -> list[dict]:
    from psycopg.rows import dict_row

    schema = _schema()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    with _pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(f'SELECT * FROM "{schema}".events WHERE event_time >= %s', (cutoff,))
            return list(cur.fetchall())


def _local_day(value) -> str:
    if isinstance(value, datetime):
        return value.astimezone(_SHANGHAI).strftime("%Y-%m-%d")
    try:
        return datetime.fromisoformat(str(value)).astimezone(_SHANGHAI).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return str(value or "")[:10]


def _domain(url: str) -> str:
    host = (urlparse(url or "").hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def _extra(row: dict) -> dict:
    return row.get("extra") if isinstance(row.get("extra"), dict) else {}


def click_counts_by_urls(urls: list[str], today_str: str) -> dict[str, dict]:
    """返回链接累计/当日点击量；累计口径不受 90 天分析窗口限制。"""
    wanted = list(dict.fromkeys(url for url in urls if url))
    if not wanted:
        return {}

    from psycopg.rows import dict_row

    try:
        day = datetime.strptime(today_str, "%Y-%m-%d").replace(tzinfo=_SHANGHAI)
    except (TypeError, ValueError):
        day = datetime.now(_SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = day.astimezone(timezone.utc)
    end_utc = (day + timedelta(days=1)).astimezone(timezone.utc)
    schema = _schema()
    counts = {url: {"total": 0, "today": 0} for url in wanted}
    with _pool().connection() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"""
                SELECT source_url, COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE event_time >= %s AND event_time < %s) AS today
                FROM "{schema}".events
                WHERE event = 'item_click' AND source_url = ANY(%s)
                GROUP BY source_url
                """,
                (start_utc, end_utc, wanted),
            )
            for row in cur.fetchall():
                counts[row["source_url"]] = {
                    "total": int(row["total"] or 0),
                    "today": int(row["today"] or 0),
                }
    return counts


def query_events_aggregate(days: int = 7) -> dict:
    """保持现有 analytics.html 数据结构，数据来源改为 PostgreSQL。"""
    days = max(1, min(int(days or 7), 90))
    rows = _rows(days)
    by_event: dict[str, int] = {}
    sessions = {r.get("session_id") for r in rows if r.get("session_id")}
    covered_days = {_local_day(r.get("event_time")) for r in rows}
    for row in rows:
        name = row.get("event") or row.get("event_name") or ""
        by_event[name] = by_event.get(name, 0) + 1
    totals = {
        "total": len(rows), "by_event": by_event,
        "unique_sessions": len(sessions), "days_covered": len(covered_days),
    }

    clicks = [r for r in rows if r.get("event") == "item_click"]
    grouped: dict[str, dict] = {}
    for row in clicks:
        url = row.get("source_url") or ""
        if not url:
            continue
        slot = grouped.setdefault(url, {
            "url": url, "title": "", "section": "", "task": "", "source_name": "",
            "clicks": 0, "content": "", "analysis": "",
        })
        slot["clicks"] += 1
        for key, source in (("title", "title"), ("section", "section"), ("task", "task"), ("content", "content")):
            if row.get(source):
                slot[key] = row[source]
    top_items = sorted(grouped.values(), key=lambda x: (-x["clicks"], x["title"]))[:20]

    section_counts: dict[str, int] = {}
    task_counts: dict[str, int] = {}
    domains: dict[str, dict] = {}
    clicks_by_day_map: dict[str, int] = {}
    for row in clicks:
        section = row.get("section") or "未分类"
        task = row.get("task") or "other"
        section_counts[section] = section_counts.get(section, 0) + 1
        task_counts[task] = task_counts.get(task, 0) + 1
        domain = _domain(row.get("source_url") or "") or "(unknown)"
        dslot = domains.setdefault(domain, {"domain": domain, "clicks": 0, "tasks": set()})
        dslot["clicks"] += 1
        dslot["tasks"].add(task)
        day = (row.get("content_date") or row.get("news_date") or _local_day(row.get("event_time")))[:10]
        clicks_by_day_map[day] = clicks_by_day_map.get(day, 0) + 1
    click_total = len(clicks) or 1
    ctr_by_section = sorted([
        {"section": k, "clicks": v, "share": round(v / click_total, 3)} for k, v in section_counts.items()
    ], key=lambda x: x["clicks"], reverse=True)
    ctr_by_source = sorted([
        {"domain": k, "clicks": v["clicks"], "tasks": sorted(v["tasks"])} for k, v in domains.items()
    ], key=lambda x: x["clicks"], reverse=True)[:20]
    ctr_by_task = sorted([
        {"task": k, "clicks": v} for k, v in task_counts.items()
    ], key=lambda x: x["clicks"], reverse=True)
    clicks_by_day = [{"date": k, "clicks": v} for k, v in sorted(clicks_by_day_map.items())]

    page_views = [r for r in rows if r.get("event") == "page_view"]
    pv_sessions = {r.get("session_id") for r in page_views if r.get("session_id")}
    page_pv = len(page_views) + max(0, len(sessions) - len(pv_sessions))
    hb_by_session: dict[str, float] = {}
    hb_by_day: dict[str, dict[str, float]] = {}
    depth_by_session: dict[str, int] = {}
    section_slots: dict[str, dict] = {}
    source_pv: dict[str, int] = {}
    campaign_pv: dict[str, int] = {}

    labels = {"featured":"今日精选","industry":"行业动态","policy":"政策动态","wiki":"百运百科","tech":"科技动态"}
    for row in rows:
        sid = row.get("session_id") or ""
        event = row.get("event") or ""
        day = _local_day(row.get("event_time"))
        section = labels.get((row.get("section") or "").strip(), (row.get("section") or "未分类").strip())
        slot = section_slots.setdefault(section, {
            "section": section, "label": section, "sessions": set(), "pv": 0,
            "pv_sessions": set(), "clicks": 0, "tab_switch": 0,
            "elapsed": {}, "depth": {},
        })
        if sid:
            slot["sessions"].add(sid)
        if event == "page_view":
            slot["pv"] += 1
            if sid:
                slot["pv_sessions"].add(sid)
            ex = _extra(row)
            src = str(ex.get("utm_source") or "").strip() or "(直接访问)"
            camp = str(ex.get("utm_campaign") or "").strip() or "(无活动)"
            source_pv[src] = source_pv.get(src, 0) + 1
            campaign_pv[camp] = campaign_pv.get(camp, 0) + 1
        elif event == "item_click":
            slot["clicks"] += 1
        elif event == "tab_switch":
            slot["tab_switch"] += 1
        elif event == "heartbeat" and sid:
            try:
                sec = min(float(_extra(row).get("elapsed_sec") or 0), 600)
            except (TypeError, ValueError):
                sec = 0
            hb_by_session[sid] = max(sec, hb_by_session.get(sid, 0))
            hb_by_day.setdefault(day, {})[sid] = max(sec, hb_by_day.setdefault(day, {}).get(sid, 0))
            slot["elapsed"][sid] = max(sec, slot["elapsed"].get(sid, 0))
        elif event == "scroll_depth" and sid:
            try:
                depth = int(float(_extra(row).get("depth") or 0))
            except (TypeError, ValueError):
                depth = 0
            depth_by_session[sid] = max(depth, depth_by_session.get(sid, 0))
            slot["depth"][sid] = max(depth, slot["depth"].get(sid, 0))

    def med(values) -> float:
        vals = list(values)
        return round(float(median(vals)), 1) if vals else 0

    elapsed = list(hb_by_session.values())
    depth_buckets = {str(b): sum(1 for value in depth_by_session.values() if value >= b) for b in (25,50,75,100)}
    by_section = []
    for slot in section_slots.values():
        vals = list(slot["elapsed"].values())
        buckets = {str(b): sum(1 for value in slot["depth"].values() if value >= b) for b in (25,50,75,100)}
        uv = len(slot["sessions"])
        by_section.append({
            "section": slot["section"], "label": slot["label"], "uv": uv,
            "pv": slot["pv"] + max(0, uv-len(slot["pv_sessions"])),
            "clicks": slot["clicks"], "tab_switch": slot["tab_switch"],
            "avg_read_sec": round(sum(vals)/len(vals),1) if vals else 0,
            "median_read_sec": med(vals), "full_read_users": buckets["100"], "scroll_depth": buckets,
        })
    by_section.sort(key=lambda x: (x["uv"], x["clicks"]), reverse=True)

    per_day: dict[str, dict] = {}
    for row in rows:
        day = _local_day(row.get("event_time"))
        slot = per_day.setdefault(day, {"sessions": set(), "events": 0, "pv": 0, "pv_sessions": set(), "clicks": 0})
        slot["events"] += 1
        if row.get("session_id"):
            slot["sessions"].add(row["session_id"])
        if row.get("event") == "page_view":
            slot["pv"] += 1
            if row.get("session_id"):
                slot["pv_sessions"].add(row["session_id"])
        if row.get("event") == "item_click":
            slot["clicks"] += 1
    end = datetime.now(_SHANGHAI).date()
    start = end - timedelta(days=days-1)
    read_by_day = []
    cursor = start
    while cursor <= end:
        day = cursor.isoformat()
        slot = per_day.get(day, {"sessions":set(),"events":0,"pv":0,"pv_sessions":set(),"clicks":0})
        vals = list(hb_by_day.get(day, {}).values())
        uv = len(slot["sessions"])
        read_by_day.append({
            "date": day, "uv": uv, "pv": slot["pv"]+max(0,uv-len(slot["pv_sessions"])),
            "clicks": slot["clicks"], "events": slot["events"], "read_sessions": len(vals),
            "avg_read_sec": round(sum(vals)/len(vals),1) if vals else 0, "median_read_sec": med(vals),
        })
        cursor += timedelta(days=1)

    return {
        "days": days, "totals": totals, "top_items": top_items,
        "ctr_by_section": ctr_by_section, "ctr_by_source": ctr_by_source,
        "ctr_by_task": ctr_by_task, "clicks_by_day": clicks_by_day,
        "page": {
            "days": days, "pv": page_pv, "uv": len(sessions),
            "avg_read_sec": round(sum(elapsed)/len(elapsed),1) if elapsed else 0,
            "median_read_sec": med(elapsed), "scroll_depth": depth_buckets,
            "pv_by_source": sorted([{"source":k,"pv":v} for k,v in source_pv.items()],key=lambda x:x["pv"],reverse=True)[:20],
            "pv_by_campaign": sorted([{"campaign":k,"pv":v} for k,v in campaign_pv.items()],key=lambda x:x["pv"],reverse=True)[:20],
            "read_by_day": read_by_day, "by_section": by_section,
        },
    }
