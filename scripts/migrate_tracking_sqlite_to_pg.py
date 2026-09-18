#!/usr/bin/env python3
"""将历史 SQLite 埋点幂等迁移到 TRACKING_DATABASE_URL 指向的 PostgreSQL。

默认只预检；显式传入 --execute 才会写 PG。旧记录没有 event_id 时使用
``legacy_sqlite_<id>``，因此重复执行不会重复导入。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import tracking_pg  # noqa: E402


LEGACY_TO_CANONICAL = {
    "page_view": "mn_page_view",
    "item_click": "mn_card_click",
    "outlink_click": "mn_outlink_click",
    "tab_switch": "mn_section_switch",
}

PG_COLUMNS = (
    "event_time", "client_event_time", "event_id", "event_name", "schema_version",
    "session_id", "event", "user_id", "user_name", "user_code", "department_id",
    "user_role", "page_id", "page_instance_id", "entry_channel", "news_date", "env",
    "client_type", "section", "task", "source_url", "title", "content", "content_date",
    "content_id", "section_id", "position", "detail_load_status", "content_title",
    "content_keywords", "content_body", "close_type", "from_section_id", "to_section_id",
    "from_date", "to_date", "source", "outlink_domain", "load_status",
    "detail_duration_ms", "page_duration_ms", "push_digest", "section_counts", "extra",
)
INTEGER_COLUMNS = {"position", "detail_duration_ms", "page_duration_ms"}


def _event_time(value) -> datetime:
    raw = str(value or "").strip()
    if raw:
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=parsed.tzinfo or timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _extra(value) -> str:
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    try:
        parsed = json.loads(value or "{}")
        return json.dumps(parsed if isinstance(parsed, dict) else {}, ensure_ascii=False)
    except (TypeError, ValueError, json.JSONDecodeError):
        return "{}"


def _convert(row: sqlite3.Row) -> dict:
    source = dict(row)
    storage_name = str(source.get("event") or source.get("event_name") or "").strip()
    canonical_name = str(source.get("event_name") or "").strip()
    if not canonical_name:
        canonical_name = LEGACY_TO_CANONICAL.get(storage_name, storage_name)
    result = {}
    for column in PG_COLUMNS:
        value = source.get(column)
        if column == "event_time":
            value = _event_time(value)
        elif column == "client_event_time":
            value = value or ""
        elif column == "event_id":
            value = value or f"legacy_sqlite_{source['id']}"
        elif column == "event_name":
            value = canonical_name
        elif column == "schema_version":
            value = value or "legacy"
        elif column == "event":
            value = storage_name
        elif column == "extra":
            value = _extra(value)
        elif column in INTEGER_COLUMNS:
            value = int(value) if value not in (None, "") else None
        else:
            value = str(value or "")
        result[column] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="历史埋点 SQLite → PostgreSQL 幂等迁移")
    parser.add_argument("--sqlite", type=Path, default=ROOT / "data" / "weeks.db")
    parser.add_argument("--execute", action="store_true", help="确认写入 PostgreSQL；不传则只预检")
    args = parser.parse_args()

    if not args.sqlite.is_file():
        parser.error(f"SQLite 文件不存在: {args.sqlite}")
    if not tracking_pg.enabled():
        parser.error("请先设置 TRACKING_DATABASE_URL")

    conn = sqlite3.connect(str(args.sqlite))
    conn.row_factory = sqlite3.Row
    try:
        total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        rows = conn.execute("SELECT * FROM events ORDER BY id").fetchall() if args.execute else []
    finally:
        conn.close()

    if not args.execute:
        print(f"预检完成：发现 {total} 条历史埋点。确认连接串和备份后，加 --execute 执行迁移。")
        return 0

    inserted = 0
    ignored = 0
    for index, row in enumerate(rows, 1):
        count = tracking_pg.insert_event(_convert(row))
        inserted += int(count or 0)
        ignored += 0 if count else 1
        if index % 1000 == 0:
            print(f"已处理 {index}/{total} 条")
    print(f"迁移完成：源记录 {total}，新增 {inserted}，已存在/忽略 {ignored}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
