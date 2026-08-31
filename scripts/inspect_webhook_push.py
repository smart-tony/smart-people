"""一次性预览推送：到指定时刻把今日精选+科技动态推到指定群机器人 webhook。

用法：
    nohup python3 scripts/inspect_webhook_push.py \
        --webhook https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=... \
        --at 10:25 \
        --base http://127.0.0.1:8010 \
        --daily-url http://morning.by56.com/daily \
        [--send-news] [--no-markdown] > /tmp/inspect_push.log 2>&1 &

只读拉取（schedule_side_effects=false），不触发抓取；精选未定稿时仍推（用于预览）。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta

import urllib.request

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from notifiers.wecom import send_daily_push  # noqa: E402


def _now_beijing() -> datetime:
    from datetime import timezone
    return datetime.now(timezone(timedelta(hours=8)))


def _fetch_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _sleep_until(target: datetime) -> None:
    now = _now_beijing()
    secs = (target - now).total_seconds()
    if secs <= 0:
        print(f"[inspect] 目标时刻 {target:%H:%M} 已过，立即推送", flush=True)
        return
    print(f"[inspect] 等待到 {target:%Y-%m-%d %H:%M}（约 {secs/60:.1f} 分钟后）", flush=True)
    # 分段睡，便于日志观察
    while secs > 60:
        time.sleep(min(secs - 30, 300))
        now = _now_beijing()
        secs = (target - now).total_seconds()
        print(f"[inspect] 距推送 {secs/60:.1f} 分钟", flush=True)
    if secs > 0:
        time.sleep(secs)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--webhook", required=True)
    ap.add_argument("--at", default="10:25", help="目标时刻 HH:MM（北京时间）")
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--daily-url", default="")
    ap.add_argument("--featured-limit", type=int, default=8)
    ap.add_argument("--tech-limit", type=int, default=4)
    ap.add_argument("--send-news", action="store_true", default=True, help="同时推 news 图文卡片")
    ap.add_argument("--no-news", dest="send_news", action="store_false")
    ap.add_argument("--no-markdown", action="store_true")
    args = ap.parse_args()

    # 解析目标时刻
    try:
        hh, mm = args.at.split(":", 1)
        target = _now_beijing().replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    except ValueError:
        print(f"[inspect] 非法 --at: {args.at}", file=sys.stderr)
        return 2

    _sleep_until(target)

    base = args.base.rstrip("/")
    date_str = _now_beijing().strftime("%Y-%m-%d")
    print(f"[inspect] 开始拉取内容 base={base} date={date_str}", flush=True)

    featured = _fetch_json(f"{base}/api/briefing/featured?schedule_side_effects=false")
    finalized = bool(featured.get("finalized"))
    items = featured.get("items") or []
    print(f"[inspect] 精选 finalized={finalized} count={len(items)}", flush=True)

    push_top = _fetch_json(f"{base}/api/briefing/featured/push-top?limit={args.featured_limit}")
    featured_items = push_top.get("items") or items

    briefing = _fetch_json(f"{base}/api/briefing")
    tech_items = briefing.get("items") or []
    print(f"[inspect] 科技 count={len(tech_items)}", flush=True)

    if not featured_items and not tech_items:
        print("[inspect] 无内容，跳过推送", flush=True)
        return 1

    result = {"markdown": None, "news": [], "errors": []}
    if not args.no_markdown:
        result = send_daily_push(
            args.webhook,
            featured_items,
            tech_items,
            date_str=date_str,
            daily_url=args.daily_url,
            featured_limit=args.featured_limit,
            tech_limit=args.tech_limit,
            send_news=args.send_news,
        )
    else:
        from notifiers.wecom import build_daily_push_news_articles, send_wecom
        batches = build_daily_push_news_articles(
            featured_items, tech_items, daily_url=args.daily_url,
            featured_limit=args.featured_limit, tech_limit=args.tech_limit,
        )
        for batch in batches:
            try:
                resp = send_wecom(args.webhook, batch)
                result["news"].append(resp)
            except Exception as e:
                result["errors"].append(str(e))

    print("[inspect] 推送结果：", flush=True)
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)
    return 0 if (result.get("markdown") or any(result.get("news") or [])) else 1


if __name__ == "__main__":
    raise SystemExit(main())
