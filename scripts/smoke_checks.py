"""晨间星闻每日巡检 — 纯检查函数（不联网，便于单测）。

计数口径与 daily.html 的 classifyOps / 导航栏一致：
  行业动态 = logistics-daily + crossborder-platform + shipping-port（及未命中政策规则的其他）
  政策动态 = policy-official + 命中政策关键词的 global-news 等
  百运百科 = by56-wiki
  科技动态 = /api/briefing total
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 模块中文名（明细行用）
TASK_LABELS = {
    "logistics-daily": "物流",
    "crossborder-platform": "跨境",
    "shipping-port": "航运",
    "by56-wiki": "百科",
    "policy-official": "官方",
    "global-news": "地缘",
}

# 与 daily.html 对齐
POLICY_TASKS = {"policy-official"}
POLICY_HINT_TASKS = {"global-news"}
INDUSTRY_TASKS = {"logistics-daily", "crossborder-platform", "shipping-port"}

POLICY_RE = re.compile(
    r"关税|税率|Section 301|Section 232|反倾销|反补贴|贸易救济|贸易摩擦|"
    r"tariff|duties|anti-dumping|countervailing|customs duty|de minimis|"
    r"HS编码|HS code|原产地|海关公告|清关政策|CBP|USTR|Federal Register|"
    r"OFAC|BIS|SDN|Entity List|出口管制|制裁|禁运|限制名单|地缘|红海|海峡|"
    r"封锁|战争|冲突|空域关闭|港口封锁|罢工|WTO|FTA|商务部|财政部|税则",
    re.I,
)
POLICY_STRONG_RE = re.compile(
    r"关税|税率|Section 301|反倾销|反补贴|贸易救济|贸易摩擦|CBP|USTR|OFAC|BIS|"
    r"Entity List|出口管制|制裁|地缘|红海|战争|冲突|海峡|封锁|WTO|商务部|财政部|税则",
    re.I,
)
INDUSTRY_RE = re.compile(
    r"物流|货代|运价|运费|空派|空运|海运|快递|FBA|海外仓|清关|港口|航线|船公司|"
    r"舱位|派送|卖家|平台|跨境电商|亚马逊|Temu|SHEIN|附加费|延误|"
    r"container rate|ocean freight|air cargo|port congestion|blank sailing|surcharge|capacity",
    re.I,
)

_AD_URL_RE = re.compile(r"/about(?:\.html?)?|/company/|/service/|/product/|/jobs?/", re.I)
_AD_TITLE_RE = re.compile(
    r"招聘|诚聘|求职|岗位|简历|一站式.*服务|依托专业团队|找服务|扫码咨询|限时优惠|免费试用",
    re.I,
)

DEFAULT_MIN_INDUSTRY = 5
DEFAULT_MIN_POLICY = 1
DEFAULT_MIN_FEATURED = 3


@dataclass
class SmokeResult:
    status: str = "ok"  # ok | warn | error
    health: dict = field(default_factory=dict)
    counts_by_task: dict = field(default_factory=dict)
    counts_by_section: dict = field(default_factory=dict)  # industry/policy/wiki
    industry_total: int = 0  # 与 daily「行业动态」一致，不含百科
    policy_total: int = 0
    wiki_total: int = 0
    ai_total: int = 0
    featured: dict = field(default_factory=dict)
    featured_titles: list = field(default_factory=list)
    alerts: list = field(default_factory=list)

    def add_alert(self, level: str, msg: str) -> None:
        self.alerts.append({"level": level, "msg": msg})
        if level == "error" and self.status != "error":
            self.status = "error"
        elif level == "warn" and self.status == "ok":
            self.status = "warn"


def classify_ops_section(item: dict) -> str:
    """与 daily.html classifyOps 对齐的板块归类。"""
    if not isinstance(item, dict):
        return "industry"
    task = item.get("task") or item.get("_task") or item.get("task_type") or ""
    if task == "by56-wiki":
        return "wiki"
    tags = " ".join(str(t) for t in (item.get("tags") or item.get("ai_tags") or []))
    hay = " ".join(
        str(item.get(k) or "")
        for k in (
            "title", "summary", "ai_summary", "analysis", "ai_analysis",
            "source_name", "label", "_task_label",
        )
    )
    hay = f"{hay} {tags}"
    if task in POLICY_TASKS:
        return "policy"
    if POLICY_RE.search(hay):
        if task in POLICY_HINT_TASKS or POLICY_STRONG_RE.search(hay):
            return "policy"
    if task in INDUSTRY_TASKS or INDUSTRY_RE.search(hay):
        return "industry"
    return "industry"


def _counts_from_logistics(logistics: dict) -> tuple[dict, dict]:
    by_task: dict[str, int] = {}
    by_section: dict[str, int] = {"industry": 0, "policy": 0, "wiki": 0}
    for item in logistics.get("items") or []:
        if not isinstance(item, dict):
            continue
        task = item.get("task_type") or item.get("task") or "?"
        by_task[task] = by_task.get(task, 0) + 1
        section = classify_ops_section(item)
        by_section[section] = by_section.get(section, 0) + 1
    return by_task, by_section


def run_smoke_checks(
    *,
    health: dict,
    briefing: dict,
    logistics: dict,
    featured: dict,
    daily_html: str = "",
    min_industry: int = DEFAULT_MIN_INDUSTRY,
    min_policy: int = DEFAULT_MIN_POLICY,
    min_featured: int = DEFAULT_MIN_FEATURED,
) -> SmokeResult:
    """对已抓取的接口结果做巡检，返回 SmokeResult。"""
    res = SmokeResult()

    res.health = health or {}
    if not isinstance(health, dict) or health.get("status") not in {"ok", "degraded"}:
        res.add_alert("error", f"health 接口异常：{str(health)[:120]}")
        return res
    if health.get("status") == "degraded":
        res.add_alert("warn", "health 状态 degraded（缓存过期或无数据）")
    if not health.get("llm_configured"):
        res.add_alert("warn", "LLM 未配置（DeepSeek）")

    res.counts_by_task, res.counts_by_section = _counts_from_logistics(logistics or {})
    res.industry_total = int(res.counts_by_section.get("industry") or 0)
    res.policy_total = int(res.counts_by_section.get("policy") or 0)
    res.wiki_total = int(res.counts_by_section.get("wiki") or 0)

    # 行业模块为 0（百科不算行业）
    for task in INDUSTRY_TASKS:
        if res.counts_by_task.get(task, 0) == 0:
            res.add_alert("warn", f"行业模块今日为 0：{TASK_LABELS.get(task, task)}")
    if res.wiki_total == 0:
        res.add_alert("warn", "百运百科今日为 0")
    if res.industry_total < min_industry:
        res.add_alert("warn", f"行业动态 {res.industry_total} < {min_industry}（与 daily 导航栏口径一致，不含百科）")
    if res.policy_total < min_policy:
        res.add_alert("warn", f"政策动态 {res.policy_total} < {min_policy}")

    if logistics and logistics.get("error"):
        res.add_alert("warn", f"logistics 接口返回 error：{str(logistics['error'])[:120]}")

    res.ai_total = int((briefing or {}).get("total") or 0)
    if res.ai_total == 0:
        res.add_alert("warn", "科技动态今日为 0")

    res.featured = featured or {}
    items = featured.get("items") or []
    res.featured_titles = [
        {"title": (it.get("title") or "").strip(), "url": (it.get("source_url") or "").strip()}
        for it in items
        if isinstance(it, dict)
    ]
    if not featured.get("finalized"):
        res.add_alert("warn", "今日精选尚未定稿")
    if featured.get("needs_auto_format"):
        res.add_alert("warn", "今日精选等待 LLM 自动排版")
    if len(res.featured_titles) < min_featured:
        res.add_alert("warn", f"今日精选 {len(res.featured_titles)} 条 < {min_featured}")
    for it in res.featured_titles:
        if _AD_URL_RE.search(it["url"]) or _AD_TITLE_RE.search(it["title"]):
            res.add_alert("warn", f"精选疑似广告/招聘：{it['title'][:30]}")

    if daily_html and "晨间星闻" not in daily_html:
        res.add_alert("warn", "/daily 页面未包含「晨间星闻」")

    return res
