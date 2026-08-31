"""晨间星闻每日巡检入口。

用法：
  1) 服务内置 08:30 固定早报 + 精选变动即时推（见 backend/smoke_notify.py）
  2) 手动验收：python3 scripts/daily_smoke.py
  3) 服务内：from daily_smoke import run_smoke_report

只读巡检：不触发 refresh、不触发抓取、不触发 LLM 排版。
结果：拼 markdown → 推企业微信群机器人；同时写 data/smoke_YYYY-MM-DD.json 留底。
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

# 让脚本能 import smoke_checks / notifiers
sys.path.insert(0, str(Path(__file__).resolve().parent))

from smoke_checks import run_smoke_checks  # noqa: E402
from notifiers.wecom import (  # noqa: E402
    send_wecom,
    build_markdown_report,
    send_daily_push,
)

# 晨报推送条数（网页定稿仍为 Top5）
DAILY_PUSH_FEATURED_LIMIT = 8
DAILY_PUSH_TECH_LIMIT = 4

_log = logging.getLogger("smoke")


def _env(name: str, default: str = "") -> str:
    return (os.getenv(name) or default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default


def _default_base_url() -> str:
    """容器内用 PORT(默认8000)；宿主机 cron 可用 SMOKE_BASE_URL=8010。"""
    explicit = _env("SMOKE_BASE_URL")
    if explicit:
        return explicit.rstrip("/")
    port = _env("PORT", "8000") or "8000"
    return f"http://127.0.0.1:{port}"


def _http_get_json(url: str, *, timeout: int = 15) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "morning-smoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_url": url}
    except (urllib.error.URLError, json.JSONDecodeError, TimeoutError) as e:
        return {"_network_error": str(e), "_url": url}


def _http_get_text(url: str, *, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "morning-smoke/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace")
    except Exception:
        return ""


def _today_beijing() -> str:
    from datetime import timedelta

    return (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d")


def run_smoke_report(
    *,
    reason: str = "",
    push: bool = True,
    base_url: str | None = None,
) -> dict:
    """执行一次巡检；可选推企微。供 crontab 与服务内事件触发共用。

    返回 {status, pushed, alerts, industry_total, ...}。
    """
    t0 = time.time()
    base = (base_url or _default_base_url()).rstrip("/")
    notifier = _env("SMOKE_NOTIFIER", "wecom")
    env_name = _env("SMOKE_ENV", "prod")
    reason = (reason or "").strip()

    health = _http_get_json(f"{base}/api/health")
    briefing = _http_get_json(f"{base}/api/briefing")
    # 只读巡检：禁止 logistics/featured 接口触发后台自动精选（否则 08:30 早报会连带多推）
    logistics = _http_get_json(
        f"{base}/api/briefing/logistics?schedule_side_effects=false"
    )
    featured = _http_get_json(
        f"{base}/api/briefing/featured?schedule_side_effects=false"
    )
    daily_html = _http_get_text(f"{base}/daily")

    result = run_smoke_checks(
        health=health,
        briefing=briefing,
        logistics=logistics,
        featured=featured,
        daily_html=daily_html,
        min_industry=_env_int("SMOKE_MIN_INDUSTRY", 5),
        min_policy=_env_int("SMOKE_MIN_POLICY", 1),
        min_featured=_env_int("SMOKE_MIN_FEATURED", 3),
    )

    elapsed = time.time() - t0
    date_str = _today_beijing()

    pushed = False
    push_error = ""
    if push and notifier == "wecom":
        webhook = _env("WECOM_WEBHOOK_URL")
        if not webhook:
            _log.warning("WECOM_WEBHOOK_URL 未配置，跳过推送")
            push_error = "webhook_not_configured"
        else:
            md = build_markdown_report(
                result,
                date_str=date_str,
                env=env_name,
                elapsed_sec=elapsed,
                reason=reason,
            )
            try:
                resp = send_wecom(webhook, md)
                pushed = resp.get("errcode") in (0, None)
                if not pushed:
                    push_error = str(resp)
                    _log.warning("企微返回异常: %s", resp)
            except Exception as e:
                push_error = str(e)
                _log.warning("企微推送失败: %s", e)

    data_dir = Path(__file__).resolve().parent.parent / "data"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        report_path = data_dir / f"smoke_{date_str}.json"
        report_path.write_text(
            json.dumps(
                {
                    "date": date_str,
                    "env": env_name,
                    "reason": reason,
                    "elapsed_sec": round(elapsed, 2),
                    "pushed": pushed,
                    "push_error": push_error,
                    "result": {
                        "status": result.status,
                        "health": result.health,
                        "counts_by_task": result.counts_by_task,
                        "counts_by_section": result.counts_by_section,
                        "industry_total": result.industry_total,
                        "policy_total": result.policy_total,
                        "wiki_total": result.wiki_total,
                        "ai_total": result.ai_total,
                        "featured": result.featured,
                        "featured_titles": result.featured_titles,
                        "alerts": result.alerts,
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except Exception as e:
        _log.warning("留底写入失败: %s", e)

    summary = {
        "status": result.status,
        "pushed": pushed,
        "reason": reason,
        "industry_total": result.industry_total,
        "policy_total": result.policy_total,
        "wiki_total": result.wiki_total,
        "ai_total": result.ai_total,
        "featured_count": len(result.featured_titles),
        "alerts": result.alerts,
        "elapsed_sec": round(elapsed, 2),
    }
    _log.info(
        "smoke done date=%s status=%s reason=%s industry=%s policy=%s wiki=%s "
        "ai=%s featured=%s alerts=%s pushed=%s elapsed=%.1fs",
        date_str,
        result.status,
        reason or "-",
        result.industry_total,
        result.policy_total,
        result.wiki_total,
        result.ai_total,
        len(result.featured_titles),
        len(result.alerts),
        pushed,
        elapsed,
    )
    return summary


def run_daily_admin_push(
    *,
    base_url: str | None = None,
    daily_url: str = "",
    scope: str = "all",
    confirm_prod: bool = True,
) -> dict:
    """10:30 定时全员推送：运小星 Admin 分片（正文 text + 带图 template_card）。

    与群机器人 run_daily_content_push 的区别：走 Admin 全员/部门分片，
    卡片为 news_notice 封面图。精选未定稿/无内容时跳过，交由循环重试。
    """
    base = (base_url or _default_base_url()).rstrip("/")
    date_str = _today_beijing()

    featured = _http_get_json(
        f"{base}/api/briefing/featured?schedule_side_effects=false"
    )
    summary = {
        "date": date_str,
        "featured_count": len(featured.get("items") or []),
        "tech_count": 0,
        "pushed": False,
        "push_result": None,
        "error": "",
        "channel": "admin",
        "scope": scope,
    }

    if not bool(featured.get("finalized")):
        summary["error"] = "今日精选尚未定稿，跳过推送"
        _log.info("Admin 每日推送跳过：精选未定稿")
        return summary

    push_top = _http_get_json(
        f"{base}/api/briefing/featured/push-top?limit={DAILY_PUSH_FEATURED_LIMIT}"
    )
    briefing = _http_get_json(f"{base}/api/briefing")
    featured_items = push_top.get("items") or featured.get("items") or []
    tech_items = briefing.get("items") or []
    summary["featured_count"] = len(featured_items)
    summary["tech_count"] = len(tech_items)

    if not featured_items and not tech_items:
        summary["error"] = "今日精选和科技动态均为空，跳过推送"
        _log.warning("Admin 每日推送跳过：无内容")
        return summary

    url = (daily_url or _env("PUBLISH_DAILY_URL") or _env("SMOKE_DAILY_URL") or "").strip()
    try:
        from broadcast import run_daily_broadcast
        report = run_daily_broadcast(
            scope=scope,
            featured_items=featured_items,
            tech_items=tech_items,
            date_str=date_str,
            daily_url=url,
            confirm_prod=confirm_prod,
        )
        summary["push_result"] = report
        # 只要有一片成功即视为已推（失败片由报告记录，可人工补推）
        results = report.get("results") or []
        pushed_any = any(
            (r.get("text") or {}).get("success") or (r.get("card") or {}).get("success")
            for r in results
        )
        summary["pushed"] = bool(report.get("ok")) and pushed_any
        if not summary["pushed"]:
            summary["error"] = report.get("error") or "Admin 推送无成功分片"
    except Exception as e:
        summary["error"] = str(e)
        _log.warning("Admin 每日推送失败: %s", e)

    _log.info(
        "admin daily push date=%s scope=%s featured=%s tech=%s pushed=%s",
        date_str, scope, len(featured_items), len(tech_items), summary["pushed"],
    )
    return summary


def run_daily_content_push(
    *,
    base_url: str | None = None,
    daily_url: str = "",
    push: bool = True,
) -> dict:
    """拉取今日精选 + 科技动态，拼摘要 + 图文卡片推企微。

    与 run_smoke_report 的区别：这个推「内容」（标题列表 + 图文卡片），
    而非巡检状态报告。供 08:30 固定早报和管理端手动触发共用。
    """
    base = (base_url or _default_base_url()).rstrip("/")
    date_str = _today_beijing()

    # 只读拉取，不触发副作用
    featured = _http_get_json(
        f"{base}/api/briefing/featured?schedule_side_effects=false"
    )

    summary = {
        "date": date_str,
        "featured_count": len(featured.get("items") or []),
        "tech_count": 0,
        "pushed": False,
        "push_result": None,
        "error": "",
    }

    # 精选未定稿时跳过推送（规则占位 Top5 不是正式成品），等循环重试
    featured_finalized = bool(featured.get("finalized"))
    if not featured_finalized:
        summary["error"] = "今日精选尚未定稿，跳过推送"
        _log.info("每日内容推送跳过：精选未定稿")
        return summary

    push_top = _http_get_json(
        f"{base}/api/briefing/featured/push-top?limit={DAILY_PUSH_FEATURED_LIMIT}"
    )
    if push_top.get("_http_error") or push_top.get("_network_error"):
        _log.warning(
            "push-top 拉取失败，回退定稿 Top5: %s",
            push_top.get("_http_error") or push_top.get("_network_error"),
        )
    briefing = _http_get_json(f"{base}/api/briefing")

    featured_items = push_top.get("items") or featured.get("items") or []
    if len(featured_items) < DAILY_PUSH_FEATURED_LIMIT and push_top.get("items"):
        _log.info(
            "push-top 仅 %s 条（目标 %s）",
            len(featured_items),
            DAILY_PUSH_FEATURED_LIMIT,
        )
    tech_items = briefing.get("items") or []

    summary["featured_count"] = len(featured_items)
    summary["tech_count"] = len(tech_items)

    if not featured_items and not tech_items:
        summary["error"] = "今日精选和科技动态均为空，跳过推送"
        _log.warning("每日内容推送跳过：无内容")
        return summary

    if not push:
        return summary

    webhook = _env("WECOM_WEBHOOK_URL_DAILY") or _env("WECOM_WEBHOOK_URL")
    if not webhook:
        summary["error"] = "WECOM_WEBHOOK_URL_DAILY / WECOM_WEBHOOK_URL 均未配置"
        _log.warning("晨报群 webhook 未配置，跳过内容推送")
        return summary

    # daily_url：优先参数传入，否则用 SMOKE_DAILY_URL 环境变量
    url = (daily_url or _env("SMOKE_DAILY_URL") or "").strip()
    try:
        result = send_daily_push(
            webhook,
            featured_items,
            tech_items,
            date_str=date_str,
            daily_url=url,
            featured_limit=DAILY_PUSH_FEATURED_LIMIT,
            tech_limit=DAILY_PUSH_TECH_LIMIT,
        )
        summary["pushed"] = result.get("markdown") is True or any(result.get("news") or [])
        summary["push_result"] = result
    except Exception as e:
        summary["error"] = str(e)
        _log.warning("每日内容推送失败: %s", e)

    _log.info(
        "daily content push date=%s featured=%s tech=%s pushed=%s",
        date_str,
        len(featured_items),
        len(tech_items),
        summary["pushed"],
    )
    return summary


def main() -> int:
    summary = run_smoke_report(reason="定时巡检", push=True)
    print(
        f"[smoke] status={summary['status']} industry={summary['industry_total']} "
        f"policy={summary['policy_total']} wiki={summary['wiki_total']} "
        f"ai={summary['ai_total']} featured={summary['featured_count']} "
        f"alerts={len(summary['alerts'])} pushed={summary['pushed']} "
        f"elapsed={summary['elapsed_sec']}s"
    )
    return 0 if summary["status"] != "error" else 1


if __name__ == "__main__":
    raise SystemExit(main())
