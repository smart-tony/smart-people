#!/usr/bin/env python3
"""运小星 Admin 每日推送 CLI。

用法：
  # 测试号 dry-run（不登录不发）
  python scripts/send_admin_daily.py --scope test --dry-run

  # 测试号真发
  python scripts/send_admin_daily.py --scope test

  # 试点部门（需确认）
  python scripts/send_admin_daily.py --scope prod --confirm-prod

  # 急停
  python scripts/send_admin_daily.py --abort
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

# 让 scripts/ 下的模块可互相 import
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.chdir(Path(__file__).resolve().parent.parent)

import urllib.request

from broadcast import request_abort, run_daily_broadcast


def _fetch_json(url: str, timeout: int = 10) -> dict:
    import json as _json
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return _json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"_error": str(e)}


def _load_featured_and_tech(base_url: str) -> tuple[list[dict], list[dict], str]:
    base = base_url.rstrip("/")
    featured = _fetch_json(f"{base}/api/briefing/featured")
    if featured.get("_error"):
        print(f"[warn] 拉取精选失败: {featured['_error']}", file=sys.stderr)
    finalized = bool(featured.get("finalized"))
    items = featured.get("items") or []
    if not finalized:
        print("[warn] 精选未定稿", file=sys.stderr)

    push_top = _fetch_json(f"{base}/api/briefing/featured/push-top?limit=8")
    featured_items = push_top.get("items") or items

    briefing = _fetch_json(f"{base}/api/briefing")
    tech_items = briefing.get("items") or []

    date_str = datetime.now().strftime("%Y-%m-%d")
    return featured_items, tech_items, date_str


def main() -> int:
    parser = argparse.ArgumentParser(description="运小星 Admin 每日推送")
    parser.add_argument("--scope", choices=["test", "prod", "all"], default="test")
    parser.add_argument("--confirm-prod", action="store_true", help="prod/all 必须带此标志")
    parser.add_argument("--dry-run", action="store_true", help="不登录不发，仅展示分片")
    parser.add_argument("--abort", action="store_true", help="急停当日广播")
    parser.add_argument("--daily-url", default="", help="卡片链接（默认 PUBLISH_DAILY_URL）")
    parser.add_argument("--banner", default="static/morning-card-banner.png", help="横幅图片路径（默认 morning-card-banner.png）")
    parser.add_argument("--base-url", default="", help="晨间服务地址（默认 http://127.0.0.1:8000）")
    args = parser.parse_args()

    today = datetime.now().strftime("%Y-%m-%d")

    if args.abort:
        request_abort(today)
        print(f"[ok] 已请求急停 {today}")
        return 0

    base = args.base_url or os.getenv("SMOKE_BASE_URL") or "http://127.0.0.1:8000"
    featured_items, tech_items, date_str = _load_featured_and_tech(base)
    print(f"[info] 精选 {len(featured_items)} 条，科技 {len(tech_items)} 条，日期 {date_str}")

    report = run_daily_broadcast(
        scope=args.scope,
        featured_items=featured_items,
        tech_items=tech_items,
        date_str=date_str,
        daily_url=args.daily_url,
        banner_path=args.banner,
        dry_run=args.dry_run,
        confirm_prod=args.confirm_prod,
    )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
