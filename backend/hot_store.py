"""
热门条目历史库 — 独立 SQLite 文件 data/hot.db
==============================================
把「高点击」条目从埋点 events 中沉淀出来，单独存储用于历史分析：
- hot_items：累计汇总（按 url 唯一），记录总点击、首次/最近出现、内容快照
- hot_item_daily：每日快照（date + url 唯一），记录当天点击数，用于趋势

与 weeks.db 解耦，避免埋点清理影响历史分析数据。
"""
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOT_DB_PATH = ROOT / "data" / "hot.db"
try:
    _BUSY_MS = max(1000, int(os.getenv("SQLITE_BUSY_TIMEOUT_MS", "5000")))
except ValueError:
    _BUSY_MS = 5000

try:
    HOT_ITEM_MIN_CLICKS = max(1, int(os.getenv("HOT_ITEM_MIN_CLICKS", "3")))
except ValueError:
    HOT_ITEM_MIN_CLICKS = 3

_LOCK = threading.Lock()
_READY_PATHS: set[str] = set()


def _hot_db_path() -> Path:
    """hot.db 路径：优先 env HOT_DB_PATH（测试隔离用），否则默认 data/hot.db。"""
    env = os.getenv("HOT_DB_PATH")
    if env:
        return Path(env)
    return HOT_DB_PATH


def get_hot_db() -> sqlite3.Connection:
    path = _hot_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=_BUSY_MS / 1000, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(f"PRAGMA busy_timeout={_BUSY_MS}")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        _ensure(conn, str(path.resolve()))
    except Exception:
        conn.close()
        raise
    return conn


def _ensure(conn: sqlite3.Connection, key: str):
    if key in _READY_PATHS:
        return
    with _LOCK:
        if key in _READY_PATHS:
            return
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS hot_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_url TEXT UNIQUE,
                title TEXT DEFAULT '',
                content TEXT DEFAULT '',
                section TEXT DEFAULT '',
                task TEXT DEFAULT '',
                source_name TEXT DEFAULT '',
                total_clicks INTEGER DEFAULT 0,
                first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL,
                last_updated TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_hot_total ON hot_items(total_clicks DESC);
            CREATE INDEX IF NOT EXISTS idx_hot_section ON hot_items(section);

            CREATE TABLE IF NOT EXISTS hot_item_daily (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                snapshot_date TEXT NOT NULL,
                source_url TEXT NOT NULL,
                title TEXT DEFAULT '',
                clicks INTEGER DEFAULT 0,
                section TEXT DEFAULT '',
                UNIQUE(snapshot_date, source_url)
            );
            CREATE INDEX IF NOT EXISTS idx_hot_daily_date ON hot_item_daily(snapshot_date);
            CREATE INDEX IF NOT EXISTS idx_hot_daily_url ON hot_item_daily(source_url);
        """)
        conn.commit()
        _READY_PATHS.add(key)


def upsert_hot_item(
    *,
    source_url: str,
    title: str,
    content: str,
    section: str,
    task: str,
    source_name: str,
    total_clicks: int,
    today_clicks: int,
    today_str: str,
) -> None:
    """更新累计表 + 当日快照（同一天重复调用会覆盖当日 clicks，取最新值）。"""
    if not source_url:
        return
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    conn = get_hot_db()
    try:
        conn.execute(
            """
            INSERT INTO hot_items (source_url, title, content, section, task, source_name,
                                   total_clicks, first_seen, last_seen, last_updated)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(source_url) DO UPDATE SET
                title=excluded.title, content=excluded.content, section=excluded.section,
                task=excluded.task, source_name=excluded.source_name,
                total_clicks=excluded.total_clicks, last_seen=excluded.last_seen,
                last_updated=excluded.last_updated
            """,
            (source_url, title, content, section, task, source_name,
             total_clicks, now, now, now),
        )
        conn.execute(
            """
            INSERT INTO hot_item_daily (snapshot_date, source_url, title, clicks, section)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(snapshot_date, source_url) DO UPDATE SET
                title=excluded.title, clicks=excluded.clicks, section=excluded.section
            """,
            (today_str, source_url, title, today_clicks, section),
        )
        conn.commit()
    finally:
        conn.close()


def list_hot_items(limit: int = 50, section: str = "") -> list[dict]:
    limit = max(1, min(int(limit or 50), 500))
    conn = get_hot_db()
    try:
        if section:
            rows = conn.execute(
                "SELECT * FROM hot_items WHERE section = ? ORDER BY total_clicks DESC, last_seen DESC LIMIT ?",
                (section, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM hot_items ORDER BY total_clicks DESC, last_seen DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def hot_item_trend(source_url: str, days: int = 30) -> list[dict]:
    if not source_url:
        return []
    days = max(1, min(int(days or 30), 365))
    conn = get_hot_db()
    try:
        rows = conn.execute(
            """
            SELECT snapshot_date AS date, clicks, title, section
            FROM hot_item_daily
            WHERE source_url = ?
            ORDER BY snapshot_date DESC
            LIMIT ?
            """,
            (source_url, days),
        ).fetchall()
        return [{"date": r["date"], "clicks": r["clicks"], "title": r["title"], "section": r["section"]} for r in rows]
    finally:
        conn.close()


def hot_sections() -> list[dict]:
    conn = get_hot_db()
    try:
        rows = conn.execute(
            "SELECT section, COUNT(*) AS items, SUM(total_clicks) AS clicks "
            "FROM hot_items WHERE section != '' GROUP BY section ORDER BY clicks DESC"
        ).fetchall()
        return [{"section": r["section"], "items": r["items"], "clicks": r["clicks"] or 0} for r in rows]
    finally:
        conn.close()


def list_test_hot_items() -> list[dict]:
    """列出 hot_items 中命中测试黑名单的行（dry-run 用）。"""
    from db import is_test_source_url

    conn = get_hot_db()
    try:
        rows = conn.execute(
            "SELECT source_url, title, section, total_clicks FROM hot_items"
        ).fetchall()
        return [
            {
                "source_url": r["source_url"],
                "title": r["title"],
                "section": r["section"],
                "total_clicks": r["total_clicks"],
            }
            for r in rows
            if is_test_source_url(r["source_url"])
        ]
    finally:
        conn.close()


def delete_test_hot_items() -> int:
    """删除 hot_items + hot_item_daily 中命中测试黑名单的行，返回 hot_items 删除条数。"""
    from db import is_test_source_url

    rows = list_test_hot_items()
    urls = [r["source_url"] for r in rows]
    if not urls:
        return 0
    placeholders = ",".join("?" * len(urls))
    conn = get_hot_db()
    try:
        conn.execute(f"DELETE FROM hot_items WHERE source_url IN ({placeholders})", urls)
        conn.execute(f"DELETE FROM hot_item_daily WHERE source_url IN ({placeholders})", urls)
        conn.commit()
        return len(urls)
    finally:
        conn.close()
