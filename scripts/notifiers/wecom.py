"""企业微信群机器人推送。

文档：POST https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx
msgtype=markdown 支持有限 markdown 子集（标题、加粗、引用、字体颜色 info/comment/warning）。
"""
from __future__ import annotations

import json
import urllib.request
import urllib.error

from smoke_checks import TASK_LABELS


def with_utm(url: str, *, source: str, medium: str, campaign: str = "", content: str = "") -> str:
    """给 URL 追加 UTM 归因参数（已带 query 时用 & 连接）。空 url 原样返回。"""
    if not url:
        return url
    from urllib.parse import urlencode
    params = {"utm_source": source, "utm_medium": medium}
    if campaign:
        params["utm_campaign"] = campaign
    if content:
        params["utm_content"] = content
    sep = "&" if ("?" in url) else "?"
    return f"{url}{sep}{urlencode(params)}"


def send_wecom(webhook_url: str, markdown_content: str, *, timeout: int = 10) -> dict:
    """发送 markdown 消息到企业微信群机器人。返回企微响应 dict。"""
    if not webhook_url:
        raise ValueError("WECOM_WEBHOOK_URL 未配置")
    payload = json.dumps(
        {"msgtype": "markdown", "markdown": {"content": markdown_content}},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"企微推送 HTTP {e.code}: {body}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"企微推送网络错误: {e.reason}") from None


def send_wecom_news(webhook_url: str, articles: list[dict], *, timeout: int = 10) -> dict:
    """发送图文消息（news）到企业微信群机器人。

    articles: [{"title","description","url","picurl"}]，最多 8 条。
    返回企微响应 dict。
    """
    if not webhook_url:
        raise ValueError("WECOM_WEBHOOK_URL 未配置")
    if not articles:
        raise ValueError("news 消息至少需要 1 条 article")
    payload = json.dumps(
        {"msgtype": "news", "news": {"articles": articles[:8]}},
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        webhook_url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        raise RuntimeError(f"企微 news 推送 HTTP {e.code}: {body}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"企微 news 推送网络错误: {e.reason}") from None


def build_markdown_report(
    result,
    *,
    date_str: str,
    env: str = "prod",
    elapsed_sec: float = 0.0,
    reason: str = "",
) -> str:
    """把 SmokeResult 拼成企微 markdown 文案。

    板块数字与 daily 导航栏一致：行业动态 / 政策动态 / 百运百科 / 科技动态。
    """
    del elapsed_sec  # 保留参数兼容调用方，推送文案不再展示耗时说明
    status = result.status
    icon = {"ok": "✅", "warn": "⚠️", "error": "❌"}.get(status, "•")
    color = {"ok": "info", "warn": "warning", "error": "warning"}.get(status, "info")

    lines = []
    lines.append(f"## 晨间星闻日报 {date_str}")
    lines.append(f"状态：<font color=\"{color}\">{icon} {status}</font>  环境：{env}")
    if reason:
        lines.append(f"触发：{reason}")
    lines.append("")

    h = result.health or {}
    lines.append("**接口**")
    lines.append(f"> health: {h.get('status','?')} · LLM: {'已配置' if h.get('llm_configured') else '未配置'}")
    lines.append("")

    # 与 daily 导航栏四栏对齐
    lines.append("**板块（与 daily 对齐）**")
    lines.append(f"> 行业动态: {result.industry_total}")
    lines.append(f"> 政策动态: {result.policy_total}")
    lines.append(f"> 百运百科: {result.wiki_total}")
    lines.append(f"> 科技动态: {result.ai_total}")
    lines.append("")

    industry_parts = " / ".join(
        f"{TASK_LABELS.get(t, t)}{result.counts_by_task.get(t, 0)}"
        for t in ("logistics-daily", "crossborder-platform", "shipping-port")
    )
    policy_parts = " / ".join(
        f"{TASK_LABELS.get(t, t)}{result.counts_by_task.get(t, 0)}"
        for t in ("policy-official", "global-news")
    )
    lines.append("**模块明细**")
    lines.append(f"> 行业源: {industry_parts}")
    lines.append(f"> 政策源: {policy_parts}")
    lines.append(f"> 百科源: {result.counts_by_task.get('by56-wiki', 0)}")
    lines.append("")

    feat = result.featured or {}
    feat_state = "已定稿" if feat.get("finalized") else "未定稿"
    feat_src = feat.get("source") or "?"
    lines.append(f"**今日精选**（{feat_state} · {feat_src} · {len(result.featured_titles)}条）")
    for i, it in enumerate(result.featured_titles[:5], 1):
        lines.append(f"> {i}. {it['title'][:40]}")
    if not result.featured_titles:
        lines.append("> （无）")
    lines.append("")

    lines.append("**告警**")
    if result.alerts:
        for a in result.alerts:
            tag = {"error": "❌", "warn": "⚠️"}.get(a["level"], "•")
            lines.append(f"> {tag} {a['msg']}")
    else:
        lines.append("> 无")
    return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────
# 每日内容推送：摘要 markdown + 图文卡片 news
# ─────────────────────────────────────────────────────────────────────────

def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，。！？；,.;!?") + "…"


def _format_cn_date(date_str: str) -> str:
    """2026-07-22 → 2026年7月22日；解析失败原样返回。"""
    try:
        from datetime import datetime as _dt
        d = _dt.strptime(date_str.strip(), "%Y-%m-%d")
        return f"{d.year}年{d.month}月{d.day}日"
    except (ValueError, AttributeError):
        return date_str


def build_daily_push_markdown(
    featured_items: list[dict],
    tech_items: list[dict],
    *,
    date_str: str,
    daily_url: str = "",
    featured_limit: int = 8,
    tech_limit: int = 4,
) -> str:
    """构建每日内容推送的 markdown 摘要：精选 8 + 科技 4，emoji 分区。

    排版要点：
    - 标题用中文日期（2026年7月22日）
    - 板块用 emoji 区分（🔥精选 / 🤖科技）
    - 每条加粗序号 + 标题（不展示网页来源名）
    - 底部引导访问 daily 页
    """
    cn_date = _format_cn_date(date_str)

    lines: list[str] = []
    lines.append(f"## 📰 晨间星闻 · {cn_date}")
    lines.append("")
    lines.append("**🔥 今日精选**")
    lines.append("")
    feat_shown = featured_items[:featured_limit]
    for i, it in enumerate(feat_shown, 1):
        title = _clip(it.get("title") or "", 44)
        lines.append(f"> **{i}.** {title}")
        lines.append("")
    if not feat_shown:
        lines.append("> （暂无）")
        lines.append("")

    tech_shown = tech_items[:tech_limit]
    lines.append("**🤖 科技动态**")
    lines.append("")
    for i, it in enumerate(tech_shown, 1):
        title = _clip(it.get("title") or "", 44)
        lines.append(f"> **{i}.** {title}")
        lines.append("")
    if not tech_shown:
        lines.append("> （暂无）")
        lines.append("")

    if daily_url:
        lines.append("---")
        lines.append(f"<font color=\"info\">完整内容请访问：{daily_url}</font>")
    return "\n".join(lines)


def build_daily_push_news_articles(
    featured_items: list[dict],
    tech_items: list[dict],
    *,
    daily_url: str,
    featured_limit: int = 8,
    tech_limit: int = 4,
) -> list[list[dict]]:
    """构建图文卡片列表，每批最多 8 张，返回分批后的 list of batches。

    每张卡片：title + description + url + picurl(item.image)。
    url 优先用 daily_url（点击进 /daily 页）；daily_url 为空时回退原文链接。
    默认精选 8 + 科技 4 = 12 张，分 2 批（8 + 4）。
    """
    def _card_url(item: dict) -> str:
        if daily_url:
            return daily_url
        return (item.get("source_url") or item.get("url") or "").strip()

    articles: list[dict] = []
    for it in featured_items[:featured_limit]:
        desc = it.get("what_happened") or it.get("summary") or it.get("impact") or ""
        url = _card_url(it)
        if not url:
            continue  # 无链接无法做卡片
        articles.append({
            "title": _clip(it.get("title") or "今日精选", 128),
            "description": _clip(desc, 300),
            "url": url,
            "picurl": (it.get("image") or "").strip(),
        })
    for it in tech_items[:tech_limit]:
        desc = it.get("summary") or it.get("analysis") or ""
        url = _card_url(it)
        if not url:
            continue
        articles.append({
            "title": _clip(it.get("title") or "科技动态", 128),
            "description": _clip(desc, 300),
            "url": url,
            "picurl": (it.get("image") or "").strip(),
        })
    # 分批：每批最多 8 张
    batches = [articles[i:i + 8] for i in range(0, len(articles), 8)]
    return [b for b in batches if b]


def send_daily_push(
    webhook_url: str,
    featured_items: list[dict],
    tech_items: list[dict],
    *,
    date_str: str,
    daily_url: str = "",
    timeout: int = 10,
    send_news: bool = False,
    featured_limit: int = 8,
    tech_limit: int = 4,
) -> dict:
    """发送每日内容推送：1 条 markdown 摘要；send_news=True 时追加 news 图文卡片。

    返回 {markdown: ok, news: [batch_results], errors: [...]}。
    """
    result: dict = {"markdown": None, "news": [], "errors": []}

    # 统一给 daily_url 加 UTM 归因（群机器人渠道）
    if daily_url:
        daily_url = with_utm(
            daily_url, source="wecom", medium="webhook",
            campaign=date_str, content="group_bot",
        )

    # 1. markdown 摘要
    md = build_daily_push_markdown(
        featured_items, tech_items,
        date_str=date_str, daily_url=daily_url,
        featured_limit=featured_limit, tech_limit=tech_limit,
    )
    try:
        resp = send_wecom(webhook_url, md, timeout=timeout)
        result["markdown"] = resp.get("errcode") in (0, None)
        if resp.get("errcode") not in (0, None):
            result["errors"].append(f"markdown: {resp}")
    except Exception as e:
        result["markdown"] = False
        result["errors"].append(f"markdown: {e}")

    # 2. news 图文卡片（分批，每批 ≤8）；默认不推，等后续单独触发
    if send_news:
        batches = build_daily_push_news_articles(
            featured_items, tech_items, daily_url=daily_url,
            featured_limit=featured_limit, tech_limit=tech_limit,
        )
        for idx, batch in enumerate(batches):
            try:
                resp = send_wecom_news(webhook_url, batch, timeout=timeout)
                ok = resp.get("errcode") in (0, None)
                result["news"].append(ok)
                if not ok:
                    result["errors"].append(f"news[{idx}]: {resp}")
            except Exception as e:
                result["news"].append(False)
                result["errors"].append(f"news[{idx}]: {e}")

    return result
