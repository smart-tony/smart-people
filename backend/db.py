"""
数据库层 — SQLite 替代 JSON 缓存
==================================
单文件 weeks.db，Python 自带 sqlite3，零依赖
"""
import json
import logging
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from settings import local_date_bounds, today_local

_log = logging.getLogger("tracking.store")

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "weeks.db"
try:
    DB_BUSY_TIMEOUT_MS = max(1000, int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "5000")))
except ValueError:
    DB_BUSY_TIMEOUT_MS = 5000

_SCHEMA_LOCK = threading.Lock()
_SCHEMA_READY_PATHS: set[str] = set()


def _db_path() -> Path:
    """数据库路径：优先 env WEEKS_DB_PATH（测试隔离用），否则默认 data/weeks.db。"""
    env = os.getenv("WEEKS_DB_PATH")
    if env:
        return Path(env)
    return DB_PATH


def get_db() -> sqlite3.Connection:
    """获取数据库连接（自动建表）"""
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(path),
        timeout=DB_BUSY_TIMEOUT_MS / 1000,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={DB_BUSY_TIMEOUT_MS}")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        _ensure_schema(conn, str(path.resolve()))
    except Exception:
        conn.close()
        raise
    return conn


def _ensure_schema(conn: sqlite3.Connection, key: str):
    """按库路径维度只初始化一次 schema，避免每次读请求都触发 DDL/PRAGMA 写锁。

    支持测试隔离：不同 env 指向的临时库会各自初始化。
    """
    if key in _SCHEMA_READY_PATHS:
        return
    with _SCHEMA_LOCK:
        if key in _SCHEMA_READY_PATHS:
            return
        conn.execute("PRAGMA journal_mode=WAL")
        _init_tables(conn)
        conn.commit()
        _SCHEMA_READY_PATHS.add(key)


def _init_tables(conn: sqlite3.Connection):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            source_name TEXT DEFAULT '',
            source_url TEXT UNIQUE,
            summary TEXT DEFAULT '',
            body_text TEXT DEFAULT '',
            image TEXT DEFAULT '',
            ai_score REAL DEFAULT 5.0,
            ai_tags TEXT DEFAULT '[]',
            analysis TEXT DEFAULT '',
            task_type TEXT DEFAULT '',
            status TEXT DEFAULT 'candidate',
            scraped_at TEXT NOT NULL,
            published_at TEXT DEFAULT ''
        );

        CREATE INDEX IF NOT EXISTS idx_status ON items(status);
        CREATE INDEX IF NOT EXISTS idx_task ON items(task_type);
        CREATE INDEX IF NOT EXISTS idx_score ON items(ai_score DESC);
        CREATE INDEX IF NOT EXISTS idx_scraped ON items(scraped_at);
        CREATE INDEX IF NOT EXISTS idx_source ON items(source_url);

        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_time TEXT NOT NULL,
            client_event_time TEXT DEFAULT '',
            event_id TEXT,
            event_name TEXT DEFAULT '',
            schema_version TEXT DEFAULT '1.0',
            session_id TEXT DEFAULT '',
            event TEXT NOT NULL,
            user_id TEXT DEFAULT '',
            user_name TEXT DEFAULT '',
            user_code TEXT DEFAULT '',
            department_id TEXT DEFAULT '',
            user_role TEXT DEFAULT '',
            page_id TEXT DEFAULT '',
            page_instance_id TEXT DEFAULT '',
            entry_channel TEXT DEFAULT '',
            news_date TEXT DEFAULT '',
            env TEXT DEFAULT '',
            client_type TEXT DEFAULT '',
            section TEXT DEFAULT '',
            task TEXT DEFAULT '',
            source_url TEXT DEFAULT '',
            title TEXT DEFAULT '',
            content TEXT DEFAULT '',
            content_date TEXT DEFAULT '',
            content_id TEXT DEFAULT '',
            section_id TEXT DEFAULT '',
            position INTEGER,
            detail_load_status TEXT DEFAULT '',
            content_title TEXT DEFAULT '',
            content_keywords TEXT DEFAULT '',
            content_body TEXT DEFAULT '',
            close_type TEXT DEFAULT '',
            from_section_id TEXT DEFAULT '',
            to_section_id TEXT DEFAULT '',
            from_date TEXT DEFAULT '',
            to_date TEXT DEFAULT '',
            source TEXT DEFAULT '',
            outlink_domain TEXT DEFAULT '',
            load_status TEXT DEFAULT '',
            detail_duration_ms INTEGER,
            page_duration_ms INTEGER,
            push_digest TEXT DEFAULT '',
            section_counts TEXT DEFAULT '',
            extra TEXT DEFAULT '{}'
        );
        CREATE INDEX IF NOT EXISTS idx_events_time ON events(event_time);
        CREATE INDEX IF NOT EXISTS idx_events_url ON events(source_url);
        CREATE INDEX IF NOT EXISTS idx_events_event ON events(event);
        CREATE INDEX IF NOT EXISTS idx_events_section ON events(section);
    """)
    _migrate(conn)
    _migrate_events(conn)


def _migrate(conn: sqlite3.Connection):
    """增量迁移：安全添加新列"""
    cols = {r[1] for r in conn.execute("PRAGMA table_info(items)").fetchall()}
    migrations = [
        ("body_text", "TEXT DEFAULT ''"),
        ("image", "TEXT DEFAULT ''"),
        ("analysis", "TEXT DEFAULT ''"),
        ("llm_formatted_at", "TEXT DEFAULT ''"),
    ]
    for col, typedef in migrations:
        if col not in cols:
            conn.execute(f"ALTER TABLE items ADD COLUMN {col} {typedef}")


def _migrate_events(conn: sqlite3.Connection):
    """events 表增量迁移：兼容旧匿名埋点并补齐晨间星闻 V1.0 字段。"""
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(events)").fetchall()}
    except sqlite3.OperationalError:
        return
    migrations = [
        ("content", "TEXT DEFAULT ''"),
        ("client_event_time", "TEXT DEFAULT ''"),
        ("event_id", "TEXT"),
        ("event_name", "TEXT DEFAULT ''"),
        ("schema_version", "TEXT DEFAULT '1.0'"),
        ("user_id", "TEXT DEFAULT ''"),
        ("user_name", "TEXT DEFAULT ''"),
        ("user_code", "TEXT DEFAULT ''"),
        ("department_id", "TEXT DEFAULT ''"),
        ("user_role", "TEXT DEFAULT ''"),
        ("page_id", "TEXT DEFAULT ''"),
        ("page_instance_id", "TEXT DEFAULT ''"),
        ("entry_channel", "TEXT DEFAULT ''"),
        ("news_date", "TEXT DEFAULT ''"),
        ("env", "TEXT DEFAULT ''"),
        ("client_type", "TEXT DEFAULT ''"),
        ("content_id", "TEXT DEFAULT ''"),
        ("section_id", "TEXT DEFAULT ''"),
        ("position", "INTEGER"),
        ("detail_load_status", "TEXT DEFAULT ''"),
        ("content_title", "TEXT DEFAULT ''"),
        ("content_keywords", "TEXT DEFAULT ''"),
        ("content_body", "TEXT DEFAULT ''"),
        ("close_type", "TEXT DEFAULT ''"),
        ("from_section_id", "TEXT DEFAULT ''"),
        ("to_section_id", "TEXT DEFAULT ''"),
        ("from_date", "TEXT DEFAULT ''"),
        ("to_date", "TEXT DEFAULT ''"),
        ("source", "TEXT DEFAULT ''"),
        ("outlink_domain", "TEXT DEFAULT ''"),
        ("load_status", "TEXT DEFAULT ''"),
        ("detail_duration_ms", "INTEGER"),
        ("page_duration_ms", "INTEGER"),
        ("push_digest", "TEXT DEFAULT ''"),
        ("section_counts", "TEXT DEFAULT ''"),
    ]
    for col, typedef in migrations:
        if col not in cols:
            conn.execute(f"ALTER TABLE events ADD COLUMN {col} {typedef}")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_events_event_id "
        "ON events(event_id) WHERE event_id IS NOT NULL AND event_id != ''"
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_name_time ON events(event_name, event_time)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_user_date ON events(user_id, news_date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_content ON events(content_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_page ON events(page_id, page_instance_id)")


def insert_items(items: list[dict], auto_publish: bool = True) -> int:
    """批量插入（自动跳过重复URL）。返回实际插入数。
    auto_publish=True 时直接标记为 published（适合自动抓取场景）。
    """
    if not items:
        return 0

    conn = get_db()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    status = "published" if auto_publish else "candidate"
    inserted = 0

    try:
        for item in items:
            url = item.get("source_url") or item.get("url") or ""
            if not url:
                continue
            try:
                cursor =            conn.execute("""
                INSERT OR IGNORE INTO items 
                (title, source_name, source_url, summary, body_text, image,
                 ai_score, ai_tags, analysis, task_type, status, scraped_at, published_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                item.get("title", ""),
                item.get("source_name", ""),
                url,
                item.get("summary") or item.get("ai_summary", ""),
                item.get("body_text") or item.get("content_snippet", ""),
                item.get("image", ""),
                item.get("ai_score", 5.0),
                json.dumps(item.get("ai_tags") or item.get("tags") or [], ensure_ascii=False),
                item.get("analysis") or item.get("ai_analysis", ""),
                item.get("task_type") or item.get("task", ""),
                    status,
                    now,
                    now if auto_publish else "",
                ))
                if cursor.rowcount > 0:
                    inserted += 1
            except sqlite3.IntegrityError:
                pass

        conn.commit()
        return inserted
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_published(task_type: str = None, limit: int = 100, date: str = "") -> list[dict]:
    """获取已发布的条目（按分数降序）。
    date: 可选 YYYY-MM-DD，限定当天数据。
    """
    conn = get_db()
    conditions = ["status = 'published'"]
    params: list = []

    if task_type:
        conditions.append("task_type = ?")
        params.append(task_type)
    if date:
        start, end = local_date_bounds(date)
        conditions.append("scraped_at >= ? AND scraped_at < ?")
        params.extend([start, end])

    sql = f"""
        SELECT * FROM items 
        WHERE {' AND '.join(conditions)}
        ORDER BY ai_score DESC, scraped_at DESC
        LIMIT ?
    """
    params.append(limit)
    rows = conn.execute(sql, params).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_today_items(task_types: list[str] = None, limit: int = 200, date: str = "") -> list[dict]:
    """获取指定日期（默认今天，按业务时区）已发布的条目（日报用）。"""
    day = date.strip() or today_local()
    start, end = local_date_bounds(day)
    conn = get_db()

    if task_types:
        placeholders = ",".join("?" * len(task_types))
        rows = conn.execute(f"""
            SELECT * FROM items
            WHERE status = 'published'
            AND scraped_at >= ? AND scraped_at < ?
            AND task_type IN ({placeholders})
            ORDER BY ai_score DESC
            LIMIT ?
        """, [start, end] + task_types + [limit]).fetchall()
    else:
        rows = conn.execute("""
            SELECT * FROM items
            WHERE status = 'published'
            AND scraped_at >= ? AND scraped_at < ?
            ORDER BY ai_score DESC
            LIMIT ?
        """, (start, end, limit)).fetchall()

    conn.close()
    return [_row_to_dict(r) for r in rows]


def get_dates_with_data(limit: int = 30) -> list[str]:
    """返回有数据的日期列表（最近 N 天）"""
    conn = get_db()
    rows = conn.execute("""
        SELECT DISTINCT date(scraped_at) as d
        FROM items WHERE status = 'published'
        ORDER BY d DESC LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [r["d"] for r in rows if r["d"]]


def count_by_task(date: str = "") -> dict[str, int]:
    """按 task_type 统计条目数"""
    conn = get_db()
    if date:
        start, end = local_date_bounds(date)
        rows = conn.execute("""
            SELECT task_type, COUNT(*) as cnt FROM items
            WHERE status='published' AND scraped_at >= ? AND scraped_at < ?
            GROUP BY task_type
        """, (start, end)).fetchall()
    else:
        rows = conn.execute("""
            SELECT task_type, COUNT(*) as cnt FROM items
            WHERE status='published'
            GROUP BY task_type
        """).fetchall()
    conn.close()
    return {r["task_type"] or "other": r["cnt"] for r in rows}


def count_by_task_between(start: str, end: str) -> dict[str, int]:
    """按 task_type 统计指定 UTC 时间范围内的已发布条目。"""
    conn = get_db()
    rows = conn.execute("""
        SELECT task_type, COUNT(*) as cnt FROM items
        WHERE status='published' AND scraped_at >= ? AND scraped_at < ?
        GROUP BY task_type
    """, (start, end)).fetchall()
    conn.close()
    return {r["task_type"] or "other": r["cnt"] for r in rows}


def cleanup_old_items(days: int = 90) -> int:
    """删除 N 天前的数据，避免 SQLite 长期无限增长。"""
    days = max(7, int(days or 90))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    try:
        cursor = conn.execute("DELETE FROM items WHERE scraped_at < ?", (cutoff,))
        deleted = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
        try:
            conn.execute("VACUUM")
        except sqlite3.OperationalError:
            pass
        return deleted
    finally:
        conn.close()


def cleanup_old_events(days: int = 90) -> int:
    """删除 N 天前的埋点事件，避免 events 表无限增长。"""
    days = max(7, int(days or 90))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    try:
        cursor = conn.execute("DELETE FROM events WHERE event_time < ?", (cutoff,))
        deleted = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
        return deleted
    finally:
        conn.close()


# 测试/自检来源域名黑名单：这些 host 的埋点视为脏数据，不入统计、可清洗。
_TEST_HOST_BLACKLIST = {
    "test-track.example.com",
    "verify.example",
    "deploy-check.example",
    "hot-store-test.example",
    "x.example",
    "example.com",
    "example",
}


def is_test_source_url(url: str) -> bool:
    """判定一条 url 是否属于测试/自检脏数据（*.example / *.example.com 或黑名单 host）。"""
    try:
        from urllib.parse import urlparse

        host = (urlparse(url or "").hostname or "").lower()
    except Exception:
        host = ""
    if not host:
        return False
    if host in _TEST_HOST_BLACKLIST:
        return True
    return host.endswith(".example") or host.endswith(".example.com")


def list_test_events() -> list[dict]:
    """列出 events 表中命中测试黑名单的行（dry-run 用，不删除）。"""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, event_time, event, source_url, title, section FROM events"
        ).fetchall()
        return [
            {
                "id": r["id"],
                "event_time": r["event_time"],
                "event": r["event"],
                "source_url": r["source_url"],
                "title": r["title"],
                "section": r["section"],
            }
            for r in rows
            if is_test_source_url(r["source_url"])
        ]
    finally:
        conn.close()


def delete_test_events() -> int:
    """删除 events 表中命中测试黑名单的行，返回删除条数。"""
    rows = list_test_events()
    ids = [r["id"] for r in rows]
    if not ids:
        return 0
    placeholders = ",".join("?" * len(ids))
    conn = get_db()
    try:
        cursor = conn.execute(f"DELETE FROM events WHERE id IN ({placeholders})", ids)
        deleted = cursor.rowcount if cursor.rowcount is not None else 0
        conn.commit()
        return deleted
    finally:
        conn.close()


def get_item_by_url(source_url: str) -> dict | None:
    """按 source_url 查 items 表，返回详情字段（供埋点分析详情浮层跳转用）。"""
    url = (source_url or "").strip()
    if not url:
        return None
    conn = get_db()
    try:
        r = conn.execute(
            """
            SELECT title, source_name, source_url, summary, body_text, analysis,
                   ai_score, ai_tags, task_type, scraped_at, published_at
            FROM items WHERE source_url = ? LIMIT 1
            """,
            (url,),
        ).fetchone()
        if not r:
            return None
        try:
            tags = json.loads(r["ai_tags"] or "[]")
        except (TypeError, ValueError):
            tags = []
        return {
            "title": r["title"] or "",
            "source_name": r["source_name"] or "",
            "source_url": r["source_url"] or "",
            "summary": r["summary"] or "",
            "body_text": r["body_text"] or "",
            "analysis": r["analysis"] or "",
            "ai_score": r["ai_score"],
            "ai_tags": tags,
            "task_type": r["task_type"] or "",
            "scraped_at": r["scraped_at"] or "",
            "published_at": r["published_at"] or "",
        }
    finally:
        conn.close()


def get_candidates(limit: int = 50) -> list[dict]:
    """获取候选条目（待筛选）"""
    conn = get_db()
    rows = conn.execute("""
        SELECT * FROM items 
        WHERE status = 'candidate'
        ORDER BY scraped_at DESC
        LIMIT ?
    """, (limit,)).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def update_status(source_url: str, status: str):
    """标记条目状态：candidate / published / hidden"""
    conn = get_db()
    conn.execute("UPDATE items SET status = ? WHERE source_url = ?", (status, source_url))
    conn.commit()
    conn.close()


OPS_FORMAT_TASKS = (
    "logistics-daily",
    "crossborder-platform",
    "shipping-port",
    "policy-official",
    "global-news",
)


def list_unformatted_ops_items(date: str = "", limit: int = 80) -> list[dict]:
    """当日行业/政策中尚未 DeepSeek 排版的条目（不含百科）。"""
    day = (date or "").strip() or today_local()
    start, end = local_date_bounds(day)
    placeholders = ",".join("?" * len(OPS_FORMAT_TASKS))
    conn = get_db()
    rows = conn.execute(
        f"""
        SELECT * FROM items
        WHERE status = 'published'
          AND scraped_at >= ? AND scraped_at < ?
          AND task_type IN ({placeholders})
          AND (llm_formatted_at IS NULL OR llm_formatted_at = '')
        ORDER BY ai_score DESC, scraped_at DESC
        LIMIT ?
        """,
        [start, end, *OPS_FORMAT_TASKS, limit],
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]


def update_item_llm_format(
    source_url: str,
    *,
    title: str,
    summary: str,
    analysis: str,
    formatted_at: str = "",
) -> None:
    """写入 DeepSeek 排版结果，并打标避免重复消耗 token。"""
    stamp = formatted_at or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    try:
        conn.execute(
            """
            UPDATE items
            SET title = ?, summary = ?, analysis = ?, llm_formatted_at = ?
            WHERE source_url = ?
            """,
            (title, summary, analysis, stamp, source_url),
        )
        conn.commit()
    finally:
        conn.close()


def publish_all_today():
    """一键发布今天所有候选（按业务时区「今天」）"""
    conn = get_db()
    start, end = local_date_bounds(today_local())
    conn.execute("""
        UPDATE items SET status = 'published' 
        WHERE status = 'candidate' AND scraped_at >= ? AND scraped_at < ?
    """, (start, end))
    count = conn.total_changes
    conn.commit()
    conn.close()
    return count


def get_stats() -> dict:
    """统计概览"""
    conn = get_db()
    start, end = local_date_bounds(today_local())

    total = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    published = conn.execute("SELECT COUNT(*) FROM items WHERE status='published'").fetchone()[0]
    candidates = conn.execute("SELECT COUNT(*) FROM items WHERE status='candidate'").fetchone()[0]
    today_count = conn.execute(
        "SELECT COUNT(*) FROM items WHERE scraped_at >= ? AND scraped_at < ?",
        (start, end),
    ).fetchone()[0]

    tasks = conn.execute("""
        SELECT task_type, COUNT(*) as cnt 
        FROM items WHERE status='published'
        GROUP BY task_type ORDER BY cnt DESC
    """).fetchall()

    conn.close()
    return {
        "total": total,
        "published": published,
        "candidates": candidates,
        "today": today_count,
        "by_task": {r["task_type"] or "other": r["cnt"] for r in tasks},
    }


def _row_to_dict(row) -> dict:
    d = dict(row)
    # 解析 JSON 字段
    try:
        d["ai_tags"] = json.loads(d.get("ai_tags", "[]"))
    except (json.JSONDecodeError, TypeError):
        d["ai_tags"] = []
    return d


# ────────────────────────────── 埋点事件 ──────────────────────────────

_TRACK_EVENTS = {
    "item_click", "outlink_click", "tab_switch",
    "page_view", "heartbeat", "scroll_depth",
    "mn_share_receive", "mn_page_view", "mn_card_click", "mn_detail_close",
    "mn_outlink_click", "mn_section_switch", "mn_history_switch", "mn_page_leave",
}

_LEGACY_TO_CANONICAL = {
    "page_view": "mn_page_view",
    "item_click": "mn_card_click",
    "outlink_click": "mn_outlink_click",
    "tab_switch": "mn_section_switch",
}
_CANONICAL_TO_LEGACY = {canonical: legacy for legacy, canonical in _LEGACY_TO_CANONICAL.items()}


def canonical_event_name(name: str) -> str:
    """返回标准事件名；旧事件继续兼容，技术事件保持原名。"""
    cleaned = str(name or "").strip()
    return _LEGACY_TO_CANONICAL.get(cleaned, cleaned)


def insert_event(event: dict) -> int:
    """写入一条埋点。新旧事件兼容、event_id 幂等，永远不抛异常给调用方。"""
    requested_name = str(event.get("event_name") or event.get("event") or "").strip()
    if requested_name not in _TRACK_EVENTS:
        return 0
    canonical_name = canonical_event_name(requested_name)
    storage_name = _CANONICAL_TO_LEGACY.get(canonical_name, canonical_name)

    def text(key: str, limit: int, fallback: str = "") -> str:
        return str(event.get(key) or fallback or "").strip()[:limit]

    def integer(key: str):
        try:
            value = event.get(key)
            return int(value) if value not in (None, "") else None
        except (TypeError, ValueError):
            return None

    event_id = text("event_id", 80) or str(uuid.uuid4())
    section_id = text("section_id", 64, text("section", 64))
    news_date = text("news_date", 10, text("content_date", 10))
    content_title = text("content_title", 200, text("title", 200))
    content_body = text("content_body", 2000, text("content", 2000))
    try:
        extra = json.dumps(event.get("extra") or {}, ensure_ascii=False)[:2000]
    except (TypeError, ValueError):
        extra = "{}"
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    row = {
        "event_time": now,
        "client_event_time": text("event_time", 40),
        "event_id": event_id,
        "event_name": canonical_name,
        "schema_version": text("schema_version", 16, "1.0"),
        "session_id": text("session_id", 80),
        "event": storage_name,
        "user_id": text("user_id", 128),
        "user_name": text("user_name", 128),
        "user_code": text("user_code", 128),
        "department_id": text("department_id", 256),
        "user_role": text("user_role", 128),
        "page_id": text("page_id", 80),
        "page_instance_id": text("page_instance_id", 80),
        "entry_channel": text("entry_channel", 32),
        "news_date": news_date,
        "env": text("env", 16),
        "client_type": text("client_type", 32),
        "section": section_id,
        "task": text("task", 64),
        "source_url": text("source_url", 500),
        "title": content_title,
        "content": content_body[:1000],
        "content_date": news_date,
        "content_id": text("content_id", 160),
        "section_id": section_id,
        "position": integer("position"),
        "detail_load_status": text("detail_load_status", 32),
        "content_title": content_title,
        "content_keywords": text("content_keywords", 500),
        "content_body": content_body,
        "close_type": text("close_type", 32),
        "from_section_id": text("from_section_id", 64),
        "to_section_id": text("to_section_id", 64),
        "from_date": text("from_date", 10),
        "to_date": text("to_date", 10),
        "source": text("source", 32),
        "outlink_domain": text("outlink_domain", 255),
        "load_status": text("load_status", 32),
        "detail_duration_ms": integer("detail_duration_ms"),
        "page_duration_ms": integer("page_duration_ms"),
        "push_digest": text("push_digest", 2000),
        "section_counts": text("section_counts", 2000),
        "extra": extra,
    }

    from tracking_pg import enabled as tracking_pg_enabled, insert_event as insert_pg_event
    if tracking_pg_enabled():
        try:
            row["event_time"] = datetime.now(timezone.utc)
            return insert_pg_event(row)
        except Exception as exc:
            # 已配置 PG 时禁止静默回落 SQLite，否则生产会形成两套数据源。
            _log.error("PostgreSQL 埋点写入失败: %s", exc, exc_info=True)
            return -1

    conn = get_db()
    try:
        columns = list(row)
        placeholders = ",".join("?" for _ in columns)
        cursor = conn.execute(
            f"INSERT OR IGNORE INTO events ({','.join(columns)}) VALUES ({placeholders})",
            [row[col] for col in columns],
        )
        conn.commit()
        return cursor.rowcount or 0
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return -1
    finally:
        conn.close()


def _domain_of(url: str) -> str:
    try:
        from urllib.parse import urlparse
        net = urlparse(url).netloc.lower()
        if net.startswith("www."):
            net = net[4:]
        return net
    except Exception:
        return ""


def click_counts_by_urls(urls: list[str], today_str: str = "") -> dict[str, dict]:
    """返回 {url: {total, today}}。today 按业务时区自然日（默认 Asia/Shanghai）统计。"""
    from settings import local_date_bounds, today_local
    from tracking_pg import click_counts_by_urls as pg_click_counts, enabled as tracking_pg_enabled

    if tracking_pg_enabled():
        return pg_click_counts(urls, (today_str or today_local()).strip())

    urls = [u for u in urls if u]
    if not urls:
        return {}
    day = (today_str or today_local()).strip()
    start_utc, end_utc = local_date_bounds(day)
    placeholders = ",".join("?" * len(urls))
    conn = get_db()
    try:
        rows = conn.execute(
            f"""
            SELECT source_url AS url, COUNT(*) AS total,
                   SUM(CASE WHEN event_time >= ? AND event_time < ? THEN 1 ELSE 0 END) AS today
            FROM events
            WHERE event = 'item_click' AND source_url IN ({placeholders})
            GROUP BY source_url
            """,
            [start_utc, end_utc, *urls],
        ).fetchall()
        return {
            r["url"]: {"total": r["total"] or 0, "today": r["today"] or 0}
            for r in rows
        }
    finally:
        conn.close()


def query_events_aggregate(days: int = 7) -> dict:
    """聚合最近 days 天的点击事件，供 admin 看板与调权建议使用。"""
    from tracking_pg import enabled as tracking_pg_enabled, query_events_aggregate as pg_query

    if tracking_pg_enabled():
        return pg_query(days)
    days = max(1, min(int(days or 7), 90))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_db()
    try:
        totals = {"total": 0, "by_event": {}, "unique_sessions": 0, "days_covered": 0}
        rows = conn.execute(
            "SELECT event, COUNT(*) AS cnt, COUNT(DISTINCT session_id) AS uv "
            "FROM events WHERE event_time >= ? GROUP BY event",
            (cutoff,),
        ).fetchall()
        for r in rows:
            totals["by_event"][r["event"]] = r["cnt"]
            totals["total"] += r["cnt"]
        uv = conn.execute(
            "SELECT COUNT(DISTINCT session_id) AS uv FROM events WHERE event_time >= ?",
            (cutoff,),
        ).fetchone()
        totals["unique_sessions"] = uv["uv"] if uv else 0
        dc = conn.execute(
            "SELECT COUNT(DISTINCT substr(event_time,1,10)) AS d FROM events WHERE event_time >= ?",
            (cutoff,),
        ).fetchone()
        totals["days_covered"] = dc["d"] if dc else 0

        top = conn.execute(
            """
            SELECT e.source_url AS url,
                   COALESCE(NULLIF(MAX(i.title), ''), MAX(e.title)) AS title,
                   MAX(e.section) AS section,
                   COUNT(*) AS clicks,
                   MAX(i.task_type) AS task,
                   MAX(i.source_name) AS source_name,
                   COALESCE(NULLIF(MAX(i.summary), ''),
                            NULLIF(MAX(i.analysis), ''),
                            (SELECT ev2.content FROM events ev2
                             WHERE ev2.source_url = e.source_url AND ev2.content != ''
                             ORDER BY ev2.id DESC LIMIT 1)) AS content,
                   MAX(i.analysis) AS analysis
            FROM events e
            LEFT JOIN items i ON e.source_url = i.source_url
            WHERE e.event_time >= ? AND e.event = 'item_click'
              AND e.source_url != ''
            GROUP BY e.source_url
            ORDER BY clicks DESC, title
            LIMIT 20
            """,
            (cutoff,),
        ).fetchall()
        top_items = [
            {
                "url": r["url"],
                "title": r["title"] or "",
                "section": r["section"] or "",
                "task": r["task"] or "",
                "source_name": r["source_name"] or "",
                "clicks": r["clicks"],
                "content": r["content"] or "",
                "analysis": r["analysis"] or "",
            }
            for r in top
        ]

        sec_rows = conn.execute(
            "SELECT section, COUNT(*) AS cnt FROM events "
            "WHERE event_time >= ? AND event = 'item_click' AND section != '' "
            "GROUP BY section ORDER BY cnt DESC",
            (cutoff,),
        ).fetchall()
        sec_total = sum(r["cnt"] for r in sec_rows) or 1
        ctr_by_section = [
            {"section": r["section"], "clicks": r["cnt"], "share": round(r["cnt"] / sec_total, 3)}
            for r in sec_rows
        ]

        src_rows = conn.execute(
            """
            SELECT e.source_url AS url, COUNT(*) AS clicks, MAX(i.task_type) AS task
            FROM events e
            LEFT JOIN items i ON e.source_url = i.source_url
            WHERE e.event_time >= ? AND e.event = 'item_click' AND e.source_url != ''
            GROUP BY e.source_url
            """,
            (cutoff,),
        ).fetchall()
        by_domain: dict[str, dict] = {}
        for r in src_rows:
            d = _domain_of(r["url"]) or "(unknown)"
            slot = by_domain.setdefault(d, {"domain": d, "clicks": 0, "tasks": set()})
            slot["clicks"] += r["clicks"]
            if r["task"]:
                slot["tasks"].add(r["task"])
        ctr_by_source = sorted(
            [
                {"domain": d, "clicks": v["clicks"], "tasks": sorted(v["tasks"])}
                for d, v in by_domain.items()
            ],
            key=lambda x: x["clicks"],
            reverse=True,
        )[:20]

        task_rows = conn.execute(
            """
            SELECT i.task_type AS task, COUNT(*) AS clicks
            FROM events e
            JOIN items i ON e.source_url = i.source_url
            WHERE e.event_time >= ? AND e.event = 'item_click'
            GROUP BY i.task_type ORDER BY clicks DESC
            """,
            (cutoff,),
        ).fetchall()
        ctr_by_task = [
            {"task": r["task"] or "other", "clicks": r["clicks"]} for r in task_rows
        ]

        # 每日点击序列（按 content_date 优先，回退 event_time 的日期），用于趋势图
        day_rows = conn.execute(
            """
            SELECT COALESCE(NULLIF(content_date, ''), substr(event_time, 1, 10)) AS d,
                   COUNT(*) AS clicks
            FROM events
            WHERE event_time >= ? AND event = 'item_click'
            GROUP BY d ORDER BY d
            """,
            (cutoff,),
        ).fetchall()
        clicks_by_day = [{"date": r["d"], "clicks": r["clicks"]} for r in day_rows if r["d"]]

        def _median(vals: list[float]) -> float:
            vals = sorted(vals)
            return round(vals[len(vals) // 2], 1) if vals else 0

        # ── 页面访问：同一时间窗口内的全部真实事件（随 days 变化）──
        # 访问人数 = 窗口内去重 session（与顶部「唯一访客」同一口径）
        page_uv = totals["unique_sessions"]
        pv_row = conn.execute(
            "SELECT COUNT(*) AS pv, COUNT(DISTINCT session_id) AS pv_uv "
            "FROM events WHERE event_time >= ? AND event = 'page_view' AND session_id != ''",
            (cutoff,),
        ).fetchone()
        raw_pv = pv_row["pv"] if pv_row else 0
        pv_uv = pv_row["pv_uv"] if pv_row else 0
        # 页面打开 = 实际 page_view 次数 + 有到访但从未记过打开的会话（历史埋点缺失，每人补 1 次）
        page_pv = raw_pv + max(0, page_uv - pv_uv)

        # 阅读时长：heartbeat 的 extra.elapsed_sec 取每 session 最大值再求均值/中位
        hb_rows = conn.execute(
            "SELECT session_id, extra, date(event_time, '+8 hours') AS day FROM events "
            "WHERE event_time >= ? AND event = 'heartbeat' AND session_id != ''",
            (cutoff,),
        ).fetchall()
        per_session_elapsed: dict[str, float] = {}
        per_day_session: dict[str, dict[str, float]] = {}
        for r in hb_rows:
            try:
                ex = json.loads(r["extra"] or "{}")
                sec = float(ex.get("elapsed_sec") or 0)
            except (TypeError, ValueError):
                sec = 0
            sec = min(sec, 600)  # 单次访问上限 10 分钟，挂机截掉
            if sec > per_session_elapsed.get(r["session_id"], 0):
                per_session_elapsed[r["session_id"]] = sec
            day = r["day"] or ""
            if day:
                slot = per_day_session.setdefault(day, {})
                if sec > slot.get(r["session_id"], 0):
                    slot[r["session_id"]] = sec
        elapsed_vals = sorted(per_session_elapsed.values())
        avg_read_sec = round(sum(elapsed_vals) / len(elapsed_vals), 1) if elapsed_vals else 0
        median_read_sec = _median(elapsed_vals)

        # 按天细分：北京时间日历日，窗口内每一天都出一行（无访问显示 0）
        day_all_rows = conn.execute(
            """
            SELECT date(event_time, '+8 hours') AS day,
                   COUNT(*) AS events,
                   COUNT(DISTINCT session_id) AS uv,
                   SUM(CASE WHEN event = 'page_view' THEN 1 ELSE 0 END) AS pv,
                   COUNT(DISTINCT CASE WHEN event = 'page_view' THEN session_id END) AS pv_uv,
                   SUM(CASE WHEN event = 'item_click' THEN 1 ELSE 0 END) AS clicks
            FROM events
            WHERE event_time >= ?
            GROUP BY day ORDER BY day
            """,
            (cutoff,),
        ).fetchall()
        by_day_map: dict[str, dict] = {}
        for r in day_all_rows:
            day = r["day"] or ""
            if not day:
                continue
            vals = list(per_day_session.get(day, {}).values())
            avg = round(sum(vals) / len(vals), 1) if vals else 0
            uv = r["uv"] or 0
            raw_pv = r["pv"] or 0
            pv_uv = r["pv_uv"] or 0
            opens = raw_pv + max(0, uv - pv_uv)
            by_day_map[day] = {
                "date": day,
                "uv": uv,
                "pv": opens,
                "clicks": r["clicks"] or 0,
                "events": r["events"] or 0,
                "read_sessions": len(vals),
                "avg_read_sec": avg,
                "median_read_sec": _median(vals),
            }
        end_day = datetime.strptime(today_local(), "%Y-%m-%d").date()
        start_day = end_day - timedelta(days=days - 1)
        read_by_day = []
        cursor = start_day
        empty_day = {
            "uv": 0, "pv": 0, "clicks": 0, "events": 0,
            "read_sessions": 0, "avg_read_sec": 0, "median_read_sec": 0,
        }
        while cursor <= end_day:
            key = cursor.strftime("%Y-%m-%d")
            row = by_day_map.get(key)
            if row:
                read_by_day.append(row)
            else:
                read_by_day.append({"date": key, **empty_day})
            cursor += timedelta(days=1)

        # 滚动深度：累计口径——滑到 50% 的人也计入 25%
        sd_rows = conn.execute(
            "SELECT session_id, extra FROM events "
            "WHERE event_time >= ? AND event = 'scroll_depth' AND session_id != ''",
            (cutoff,),
        ).fetchall()
        per_session_depth: dict[str, int] = {}
        for r in sd_rows:
            try:
                ex = json.loads(r["extra"] or "{}")
                depth = int(float(ex.get("depth") or 0))
            except (TypeError, ValueError):
                depth = 0
            if depth > per_session_depth.get(r["session_id"], 0):
                per_session_depth[r["session_id"]] = depth
        depth_buckets = {"25": 0, "50": 0, "75": 0, "100": 0}
        for d in per_session_depth.values():
            for b in (25, 50, 75, 100):
                if d >= b:
                    depth_buckets[str(b)] += 1

        # 渠道归因：page_view 的 extra.utm_source / utm_medium / utm_campaign
        utm_rows = conn.execute(
            "SELECT extra FROM events WHERE event_time >= ? AND event = 'page_view'",
            (cutoff,),
        ).fetchall()
        by_source: dict[str, int] = {}
        by_campaign: dict[str, int] = {}
        for r in utm_rows:
            try:
                ex = json.loads(r["extra"] or "{}")
            except (TypeError, ValueError):
                ex = {}
            src = (ex.get("utm_source") or "").strip() or "(直接访问)"
            camp = (ex.get("utm_campaign") or "").strip() or "(无活动)"
            by_source[src] = by_source.get(src, 0) + 1
            by_campaign[camp] = by_campaign.get(camp, 0) + 1
        pv_by_source = sorted(
            [{"source": k, "pv": v} for k, v in by_source.items()],
            key=lambda x: x["pv"], reverse=True,
        )[:20]
        pv_by_campaign = sorted(
            [{"campaign": k, "pv": v} for k, v in by_campaign.items()],
            key=lambda x: x["pv"], reverse=True,
        )[:20]

        # ── 分板块统计：同一时间窗口内的点击/切栏/打开 ──
        SECTION_LABELS = {
            "featured": "今日精选", "industry": "行业动态", "policy": "政策动态",
            "wiki": "百运百科", "tech": "科技动态",
        }
        LABEL_SET = set(SECTION_LABELS.values())

        def _norm_section(raw: str) -> str:
            s = (raw or "").strip()
            if s in SECTION_LABELS:
                return SECTION_LABELS[s]
            if s in LABEL_SET:
                return s
            return s or "未分类"

        sec_rows_all = conn.execute(
            """
            SELECT section, event, COUNT(*) AS cnt, COUNT(DISTINCT session_id) AS uv
            FROM events
            WHERE event_time >= ? AND section != ''
              AND event IN ('page_view','item_click','tab_switch','heartbeat','scroll_depth')
            GROUP BY section, event
            """,
            (cutoff,),
        ).fetchall()
        sec_agg: dict[str, dict] = {}
        for r in sec_rows_all:
            label = _norm_section(r["section"])
            slot = sec_agg.setdefault(label, {
                "section": label, "label": label,
                "pv": 0, "pv_uv": 0, "uv": 0, "clicks": 0, "tab_switch": 0,
            })
            ev = r["event"]
            if ev == "page_view":
                slot["pv"] += r["cnt"]
                slot["pv_uv"] += r["uv"]
            elif ev == "item_click":
                slot["clicks"] += r["cnt"]
            elif ev == "tab_switch":
                slot["tab_switch"] += r["cnt"]

        # 板块 UV：该板块下任意事件的去重 session（切栏/点击历史更完整）
        sec_uv_rows = conn.execute(
            """
            SELECT section, COUNT(DISTINCT session_id) AS uv
            FROM events
            WHERE event_time >= ? AND section != '' AND session_id != ''
            GROUP BY section
            """,
            (cutoff,),
        ).fetchall()
        for r in sec_uv_rows:
            label = _norm_section(r["section"])
            slot = sec_agg.setdefault(label, {
                "section": label, "label": label,
                "pv": 0, "pv_uv": 0, "uv": 0, "clicks": 0, "tab_switch": 0,
            })
            slot["uv"] = max(slot["uv"], r["uv"] or 0)

        # 每板块阅读时长
        sec_hb_rows = conn.execute(
            "SELECT section, session_id, extra FROM events "
            "WHERE event_time >= ? AND event = 'heartbeat' AND section != '' AND session_id != ''",
            (cutoff,),
        ).fetchall()
        sec_sess: dict[str, dict[str, float]] = {}
        for r in sec_hb_rows:
            try:
                ex = json.loads(r["extra"] or "{}")
                sec = float(ex.get("elapsed_sec") or 0)
            except (TypeError, ValueError):
                sec = 0
            label = _norm_section(r["section"])
            slot = sec_sess.setdefault(label, {})
            if sec > slot.get(r["session_id"], 0):
                slot[r["session_id"]] = sec

        sec_sd_rows = conn.execute(
            "SELECT section, session_id, extra FROM events "
            "WHERE event_time >= ? AND event = 'scroll_depth' AND section != '' AND session_id != ''",
            (cutoff,),
        ).fetchall()
        sec_depth: dict[str, dict[str, int]] = {}
        for r in sec_sd_rows:
            try:
                ex = json.loads(r["extra"] or "{}")
                dep = int(float(ex.get("depth") or 0))
            except (TypeError, ValueError):
                dep = 0
            label = _norm_section(r["section"])
            slot = sec_depth.setdefault(label, {})
            if dep > slot.get(r["session_id"], 0):
                slot[r["session_id"]] = dep

        by_section = []
        for label, slot in sec_agg.items():
            vals = list(sec_sess.get(label, {}).values())
            depths = sec_depth.get(label, {})
            buckets = {"25": 0, "50": 0, "75": 0, "100": 0}
            for d in depths.values():
                for b in (25, 50, 75, 100):
                    if d >= b:
                        buckets[str(b)] += 1
            raw_pv = slot.get("pv", 0)
            pv_uv = slot.get("pv_uv", 0)
            uv = slot.get("uv", 0)
            by_section.append({
                "section": slot["section"],
                "label": slot["label"],
                "uv": uv,
                "pv": raw_pv + max(0, uv - pv_uv),
                "clicks": slot.get("clicks", 0),
                "tab_switch": slot.get("tab_switch", 0),
                "avg_read_sec": round(sum(vals) / len(vals), 1) if vals else 0,
                "median_read_sec": _median(vals),
                "full_read_users": buckets["100"],
                "scroll_depth": buckets,
            })
        by_section.sort(key=lambda x: (x["uv"], x["clicks"]), reverse=True)

        return {
            "days": days,
            "totals": totals,
            "top_items": top_items,
            "ctr_by_section": ctr_by_section,
            "ctr_by_source": ctr_by_source,
            "ctr_by_task": ctr_by_task,
            "clicks_by_day": clicks_by_day,
            "page": {
                "days": days,
                "pv": page_pv,
                "uv": page_uv,
                "avg_read_sec": avg_read_sec,
                "median_read_sec": median_read_sec,
                "scroll_depth": depth_buckets,
                "pv_by_source": pv_by_source,
                "pv_by_campaign": pv_by_campaign,
                "read_by_day": read_by_day,
                "by_section": by_section,
            },
        }
    finally:
        conn.close()
