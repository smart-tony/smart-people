"""
今日精选 — 规则初筛、定稿存储、LLM 统一格式化
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from db import get_item_by_url, get_today_items
from settings import get_data_dir, load_config, load_llm_config, today_local

_log = logging.getLogger("featured")
_featured_lock = threading.Lock()

ROOT = Path(__file__).resolve().parent.parent
FEATURED_TASKS = {
    "logistics-daily",
    "crossborder-platform",
    "shipping-port",
    "policy-official",
    "global-news",
}
POLICY_TASKS = {"policy-official", "global-news"}
INDUSTRY_TASKS = {"logistics-daily", "crossborder-platform", "shipping-port"}
EXCLUDED_TASKS = {"by56-wiki", "ai-weekly"}

_FRAGMENT_SUMMARY_RE = re.compile(r"^[a-eA-E][）)]")
_NOISE_OPENING_RE = re.compile(r"^(?:可以先不用改|分享至|当前位置|首页\s*>)")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_VALID_THEMES = {
    "清关合规",
    "海关政策",
    "关税贸易",
    "运价舱位",
    "港口突发",
    "平台物流",
    "出货风险",
}


def load_featured_weights() -> dict:
    return load_config("featured.weights.json", {})


def get_display_max_items(weights: dict | None = None) -> int:
    """网页展示条数（默认定稿 Top5）。"""
    w = weights or load_featured_weights()
    return max(1, min(int(w.get("max_items") or 5), 15))


def get_push_max_items(weights: dict | None = None) -> int:
    """推送条数（默认定稿 Top8），不少于展示条数。"""
    w = weights or load_featured_weights()
    display = get_display_max_items(w)
    push = int(w.get("push_max_items") or 8)
    return max(display, min(push, 15))


def featured_path(date: str | None = None) -> Path:
    day = date or today_local()
    return get_data_dir() / f"featured_{day}.json"


def _item_text(item: dict) -> str:
    tags = item.get("ai_tags") or item.get("tags") or []
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except json.JSONDecodeError:
            tags = [tags]
    tag_text = " ".join(str(t) for t in tags)
    return " ".join(
        str(item.get(key) or "")
        for key in (
            "title",
            "summary",
            "body_text",
            "analysis",
            "source_name",
            "source_url",
        )
    ) + " " + tag_text


def _is_fragment_summary(text: str) -> bool:
    text = (text or "").strip()
    if len(text) < 18:
        return True
    if _FRAGMENT_SUMMARY_RE.search(text):
        return True
    if _NOISE_OPENING_RE.search(text):
        return True
    if text.startswith("）") or text.startswith(")"):
        return True
    return False


def classify_section(item: dict) -> str:
    task = item.get("task_type") or item.get("task") or ""
    if task in POLICY_TASKS:
        return "policy"
    return "industry"


def _detect_theme(text: str, weights: dict) -> tuple[str, float]:
    best_theme = ""
    best_score = 0.0
    for theme in weights.get("themes") or []:
        theme_id = str(theme.get("id") or "")
        score = float(theme.get("weight") or 0)
        hits = 0
        for keyword in theme.get("keywords") or []:
            if keyword and re.search(re.escape(keyword), text, re.I):
                hits += 1
        if hits:
            total = score + hits * 8
            if total > best_score:
                best_score = total
                best_theme = theme_id
    if not best_theme:
        return "出货风险", 0.0
    return best_theme, best_score


def _passes_hard_filters(item: dict, weights: dict | None = None) -> bool:
    task = item.get("task_type") or item.get("task") or ""
    if task not in FEATURED_TASKS:
        return False

    title = str(item.get("title") or "").strip()
    summary = str(item.get("summary") or item.get("ai_summary") or "").strip()
    if not title:
        return False
    if _is_fragment_summary(summary):
        return False

    text = _item_text(item)
    weights = weights or load_featured_weights()
    for keyword in weights.get("exclude_keywords") or []:
        if keyword and re.search(re.escape(keyword), text, re.I):
            return False

    try:
        from routes.briefing import _is_low_value_policy_item

        if _is_low_value_policy_item(item):
            return False
    except Exception as exc:
        import logging

        logging.getLogger(__name__).warning(
            "featured: 无法加载低价值政策过滤，跳过该过滤: %s", exc
        )

    if _is_fragment_summary(title):
        return False
    return True


def score_candidate(item: dict, weights: dict | None = None) -> dict:
    weights = weights or load_featured_weights()
    text = _item_text(item)
    theme, theme_score = _detect_theme(text, weights)
    score = theme_score

    task = item.get("task_type") or item.get("task") or ""
    score += float((weights.get("task_boost") or {}).get(task, 0))

    source_url = str(item.get("source_url") or item.get("url") or "").lower()
    host = ""
    try:
        host = urlparse(source_url).netloc.replace("www.", "")
    except Exception:
        host = ""
    for pattern, boost in (weights.get("source_boost") or {}).items():
        if pattern in source_url or pattern in host:
            score += float(boost)

    ai_score = float(item.get("ai_score") or 0)
    if ai_score > 0:
        score += min(ai_score, 10) * 0.5

    priority = 9
    for theme_cfg in weights.get("themes") or []:
        if theme_cfg.get("id") == theme:
            priority = int(theme_cfg.get("priority", 9))
            break

    return {
        **item,
        "theme": theme,
        "featured_score": round(score, 2),
        "featured_priority": priority,
        "theme_score": theme_score,
        "section": classify_section(item),
    }


def _featured_screen_path(date: str | None = None) -> Path:
    day = date or today_local()
    return get_data_dir() / f"featured_screen_{day}.json"


def _shortlist_fingerprint(candidates: list[dict]) -> str:
    import hashlib

    urls = sorted(
        str(c.get("source_url") or c.get("url") or "").strip()
        for c in candidates
        if str(c.get("source_url") or c.get("url") or "").strip()
    )
    return hashlib.md5("|".join(urls).encode("utf-8")).hexdigest()


def _load_featured_screen_cache(date: str, fingerprint: str) -> dict | None:
    path = _featured_screen_path(date)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        if data.get("fingerprint") != fingerprint:
            return None
        return data
    except (OSError, json.JSONDecodeError):
        return None


def _save_featured_screen_cache(payload: dict, date: str) -> None:
    import os
    import tempfile

    path = _featured_screen_path(date)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        **payload,
        "date": date,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    fd, tmp_name = tempfile.mkstemp(prefix="featured_screen_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _call_featured_screen_llm(candidates: list[dict]) -> dict[str, str] | None:
    """一次批量审核。返回 {url: 'keep'|'reject'}；失败返回 None（调用方回退）。"""
    llm_config = load_llm_config()
    api_key = str(llm_config.get("api_key") or "")
    if not api_key or api_key == "***":
        return None
    try:
        from routes.llm import get_llm_client
    except Exception:
        return None
    client = get_llm_client()
    if client is None:
        return None

    lines = []
    for i, item in enumerate(candidates, 1):
        url = str(item.get("source_url") or item.get("url") or "").strip()
        title = str(item.get("title") or "").strip()[:80]
        summary = str(item.get("summary") or item.get("ai_summary") or "").strip()[:180]
        source = str(item.get("source_name") or "").strip()[:40]
        lines.append(f"{i}. url={url}\n   来源={source}\n   标题={title}\n   摘要={summary}")

    system_prompt = (
        "你是百运网晨间精选审核员。只判断条目是否适合进入「今日精选」候选。"
        "拒绝招聘/求职、公司介绍页、官网 about、自家服务推广、一站式产品软广、营销落地页。"
        "保留行业新闻、政策、港口/运价/合规/出货风险等实操干货（即使来自货代站文章页）。"
        "输出严格 JSON，不要 markdown。"
    )
    user_prompt = (
        "对下列候选逐条给出 keep 或 reject，输出 JSON：\n"
        "{\n"
        '  "results": [\n'
        '    {"url": "...", "decision": "keep|reject", "reason": "简短中文原因"}\n'
        "  ]\n"
        "}\n"
        "规则：\n"
        "- reject：招聘求职、公司介绍/about、服务产品推广、营销软文、找服务/扫码咨询\n"
        "- keep：真实行业/政策动态、港口突发、运价舱位、清关合规等销售可用情报\n"
        "- 不确定时 keep（宁缺勿滥仅用于明显广告/招聘）\n\n"
        + "\n".join(lines)
    )

    try:
        response = client.chat.completions.create(
            model=llm_config.get("model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
            max_tokens=min(int(llm_config.get("max_tokens", 2048)), 1200),
            timeout=30,
        )
        content = _strip_json_fence(response.choices[0].message.content or "")
        parsed = json.loads(content)
    except Exception as exc:
        _log.warning("精选 LLM 审核失败，回退规则结果: %s", exc)
        return None

    if not isinstance(parsed, dict):
        return None
    results = parsed.get("results")
    if not isinstance(results, list):
        return None

    decisions: dict[str, str] = {}
    for row in results:
        if not isinstance(row, dict):
            continue
        url = str(row.get("url") or "").strip()
        decision = str(row.get("decision") or "").strip().lower()
        if not url or decision not in {"keep", "reject"}:
            continue
        decisions[url] = decision
    return decisions or None


def screen_featured_candidates_with_llm(
    candidates: list[dict],
    date: str | None = None,
    *,
    use_cache: bool = True,
) -> tuple[list[dict], dict]:
    """对精选短名单做一次 LLM 批量审核，剔除招聘/公司广告。

    失败或未配置 LLM 时原样返回（不挡整批）。
    返回 (kept_candidates, meta)。
    """
    day = date or today_local()
    if not candidates:
        return [], {"screened": False, "rejected": [], "from_cache": False, "skipped": "empty"}

    fingerprint = _shortlist_fingerprint(candidates)
    if use_cache:
        cached = _load_featured_screen_cache(day, fingerprint)
        if cached is not None:
            rejected = set(cached.get("rejected_urls") or [])
            kept = [
                c for c in candidates
                if str(c.get("source_url") or c.get("url") or "").strip() not in rejected
            ]
            return kept, {
                "screened": True,
                "rejected": list(rejected),
                "from_cache": True,
                "rejected_count": len(rejected),
            }

    decisions = _call_featured_screen_llm(candidates)
    if decisions is None:
        return candidates, {
            "screened": False,
            "rejected": [],
            "from_cache": False,
            "skipped": "llm_unavailable_or_failed",
        }

    rejected = [
        str(c.get("source_url") or c.get("url") or "").strip()
        for c in candidates
        if decisions.get(str(c.get("source_url") or c.get("url") or "").strip()) == "reject"
    ]
    rejected_set = set(u for u in rejected if u)
    kept = [
        c for c in candidates
        if str(c.get("source_url") or c.get("url") or "").strip() not in rejected_set
    ]
    if use_cache:
        try:
            _save_featured_screen_cache(
                {
                    "fingerprint": fingerprint,
                    "rejected_urls": sorted(rejected_set),
                    "kept_urls": [
                        str(c.get("source_url") or c.get("url") or "").strip()
                        for c in kept
                        if str(c.get("source_url") or c.get("url") or "").strip()
                    ],
                },
                day,
            )
        except Exception as exc:
            _log.warning("精选审核缓存写入失败: %s", exc)

    _log.info(
        "精选 LLM 审核完成 date=%s shortlist=%d rejected=%d kept=%d",
        day,
        len(candidates),
        len(rejected_set),
        len(kept),
    )
    return kept, {
        "screened": True,
        "rejected": sorted(rejected_set),
        "from_cache": False,
        "rejected_count": len(rejected_set),
    }


def _normalize_title_for_dedupe(title: str) -> str:
    """标题归一化：去掉标点/常见套话，便于识别同源转载。"""
    text = str(title or "").lower()

    def _url_slug(match: re.Match) -> str:
        path = match.group(0).rstrip("/").rsplit("/", 1)[-1]
        return re.sub(r"[\W_]+", "", path)[:24]

    # 保留 URL 末段，避免「排版-https://…/a」与「…/b」归一后都变成「排版」
    text = re.sub(r"https?://\S+", _url_slug, text)
    for src, dst in (
        ("美国对华", "美对华"),
        ("中华人民共和国", ""),
        ("商务部", ""),
        ("中方", ""),
        ("海关总署", ""),
        ("上海海关", "上海"),
        ("伪瞒报", "瞒报"),
        ("长期附加税", "附加税"),
    ):
        text = text.replace(src, dst)
    text = re.sub(
        r"(发布|通知|安排|调整|坚决反对|通报|详解|指南|解读|宣判|获实刑|人均)",
        "",
        text,
    )
    # 转载常改写件数/金额（如 3851万）；保留 301/12.5 等政策数字
    text = re.sub(r"\d{4,}万?", "", text)
    text = re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)
    return text


def _titles_near_duplicate(title_a: str, title_b: str, *, ratio: float = 0.68) -> bool:
    """判断两条标题是否实质同一事件（同源转载/略改写）。"""
    from difflib import SequenceMatcher

    a = _normalize_title_for_dedupe(title_a)
    b = _normalize_title_for_dedupe(title_b)
    if len(a) < 6 or len(b) < 6:
        return False
    # 仅末尾编号不同（…0 / …1）视为不同条目，避免模板标题误杀
    a_base, b_base = re.sub(r"\d+$", "", a), re.sub(r"\d+$", "", b)
    if (
        a_base
        and a_base == b_base
        and re.search(r"\d+$", a)
        and re.search(r"\d+$", b)
        and a != b
    ):
        return False
    if a == b or a in b or b in a:
        return True
    return SequenceMatcher(None, a, b).ratio() >= max(0.5, min(float(ratio), 0.95))


def _featured_content_near_duplicate(
    item_a: dict,
    item_b: dict,
    *,
    ratio: float = 0.68,
) -> bool:
    """LLM 排版后的内容相似度。

    以排版后标题为主；摘要高度重合时仅在标题也近重复的前提下确认同事件，
    避免共用套话摘要 / 编号模板标题误杀。
    """
    title_a = str(item_a.get("title") or "")
    title_b = str(item_b.get("title") or "")
    if not _titles_near_duplicate(title_a, title_b, ratio=ratio):
        return False
    what_a = str(item_a.get("what_happened") or item_a.get("summary") or "")
    what_b = str(item_b.get("what_happened") or item_b.get("summary") or "")
    na = _normalize_title_for_dedupe(what_a)
    nb = _normalize_title_for_dedupe(what_b)
    # 标题已近重复：无可用摘要时直接判重；有摘要则摘要也需相近（或一侧缺失）
    if len(na) < 12 or len(nb) < 12:
        return True
    return _titles_near_duplicate(what_a, what_b, ratio=ratio)


def _is_near_dup_of_picked(
    item: dict,
    picked: list[dict],
    *,
    ratio: float = 0.68,
) -> bool:
    return any(
        _featured_content_near_duplicate(item, prev, ratio=ratio)
        for prev in picked
    )


def _call_featured_dedupe_llm(items: list[dict]) -> dict | None:
    """整批一次 LLM 判重。成功返回解析后的 dict，失败返回 None。"""
    llm_config = load_llm_config()
    api_key = str(llm_config.get("api_key") or "")
    if not api_key or api_key == "***":
        return None
    try:
        from routes.llm import get_llm_client
    except Exception:
        return None
    client = get_llm_client()
    if client is None:
        return None

    lines = []
    for i, item in enumerate(items, 1):
        title = str(item.get("title") or "").strip()[:80]
        what = str(item.get("what_happened") or item.get("summary") or "").strip()[:180]
        theme = str(item.get("theme") or "").strip()[:20]
        url = str(item.get("source_url") or "").strip()[:120]
        lines.append(
            f"{i}. theme={theme}\n"
            f"   title={title}\n"
            f"   what_happened={what}\n"
            f"   url={url}"
        )

    system_prompt = (
        "你是百运网晨间精选去重审核员。"
        "判断列表中哪些条目报道同一核心事件（同源转载、改写标题、补充细节仍算同一事件）。"
        "不要因为主题标签不同就判成不同事件。"
        "不同港口/不同政策/不同公司的独立新闻应判为不重复。"
        "只输出 JSON，不要 markdown。"
    )
    user_prompt = (
        "下列精选条目已按优先级从高到低排列。请做同事件去重，保留每组同事件中序号最小的一条。\n"
        "输出 JSON：\n"
        "{\n"
        '  "keep_indexes": [1, 2, 4],\n'
        '  "drop": [{"index": 3, "duplicate_of": 1, "reason": "一句话中文原因"}]\n'
        "}\n"
        "规则：\n"
        "- keep_indexes：应保留的 1-based 序号，按原顺序\n"
        "- 同一主体+同一政策/事故/航次调整只保留最早出现的一条\n"
        "- 同领域但具体事件不同必须都保留\n"
        "- 不确定时倾向保留（不要误杀）\n"
        "- drop 可为空数组；keep_indexes 不得为空（至少保留最高优先级一条）\n\n"
        + "\n".join(lines)
    )

    try:
        response = client.chat.completions.create(
            model=llm_config.get("model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0,
            max_tokens=min(int(llm_config.get("max_tokens", 2048)), 500),
            timeout=30,
        )
        content = _strip_json_fence(response.choices[0].message.content or "")
        parsed = json.loads(content)
    except Exception as exc:
        _log.warning("精选 LLM 判重失败，回退保留全部: %s", exc)
        return None

    if not isinstance(parsed, dict):
        return None
    return parsed


def llm_dedupe_featured_batch(
    items: list[dict],
    *,
    weights: dict | None = None,
) -> tuple[list[dict], list[dict]]:
    """整批一次 LLM 判重（方案 A）。

    返回 (kept_items, drop_meta)。
    未启用 / 不足 2 条 / 调用失败且 on_failure=keep → 原样返回。
    """
    weights = weights or load_featured_weights()
    if os.environ.get("FEATURED_DISABLE_LLM_DEDUPE", "").strip() in {"1", "true", "yes"}:
        return list(items), []
    if not bool(weights.get("llm_dedupe_enabled", True)):
        return list(items), []
    if str(weights.get("llm_dedupe_mode") or "batch").strip().lower() != "batch":
        return list(items), []

    max_items = max(2, int(weights.get("llm_dedupe_max_items") or 16))
    pool = [it for it in items if isinstance(it, dict)][:max_items]
    if len(pool) < 2:
        return list(items), []

    parsed = _call_featured_dedupe_llm(pool)
    on_failure = str(weights.get("llm_dedupe_on_failure") or "keep").strip().lower()
    if parsed is None:
        if on_failure == "keep":
            return list(items), []
        return list(items[:1]), [
            {
                "index": idx,
                "source_url": str(pool[idx - 1].get("source_url") or ""),
                "reason": "llm_dedupe_failed",
            }
            for idx in range(2, len(pool) + 1)
        ]

    keep_raw = parsed.get("keep_indexes") or parsed.get("keep") or []
    keep_indexes: list[int] = []
    seen_idx: set[int] = set()
    for raw in keep_raw:
        try:
            idx = int(raw)
        except (TypeError, ValueError):
            continue
        if idx < 1 or idx > len(pool) or idx in seen_idx:
            continue
        seen_idx.add(idx)
        keep_indexes.append(idx)

    if not keep_indexes:
        _log.warning("精选 LLM 判重返回空 keep_indexes，回退保留全部")
        return list(items), []

    # 保持原相对顺序
    keep_indexes.sort()
    kept = [pool[i - 1] for i in keep_indexes]
    # 超出 max_items 截断的尾巴：若未被送去判重，追加在后（保守保留）
    if len(items) > len(pool):
        kept.extend(items[len(pool) :])

    drop_meta: list[dict] = []
    for raw in parsed.get("drop") or []:
        if not isinstance(raw, dict):
            continue
        try:
            idx = int(raw.get("index"))
        except (TypeError, ValueError):
            continue
        if idx < 1 or idx > len(pool) or idx in seen_idx:
            continue
        dup_of = raw.get("duplicate_of")
        try:
            dup_of = int(dup_of) if dup_of is not None else None
        except (TypeError, ValueError):
            dup_of = None
        if dup_of is not None and (dup_of < 1 or dup_of > len(pool) or dup_of not in seen_idx):
            dup_of = None
        drop_meta.append(
            {
                "index": idx,
                "duplicate_of": dup_of,
                "reason": str(raw.get("reason") or "")[:120],
                "source_url": str(pool[idx - 1].get("source_url") or ""),
                "title": str(pool[idx - 1].get("title") or "")[:80],
            }
        )
    # 模型漏报的 drop：池内未进 keep 的也记一笔
    for idx in range(1, len(pool) + 1):
        if idx in seen_idx:
            continue
        if any(d.get("index") == idx for d in drop_meta):
            continue
        drop_meta.append(
            {
                "index": idx,
                "duplicate_of": None,
                "reason": "not_in_keep_indexes",
                "source_url": str(pool[idx - 1].get("source_url") or ""),
                "title": str(pool[idx - 1].get("title") or "")[:80],
            }
        )

    if drop_meta:
        _log.info(
            "精选 LLM 判重丢弃 %d 条 keep=%d",
            len(drop_meta),
            len(keep_indexes),
        )
    return kept, drop_meta


def _match_event_cluster(item: dict, clusters: list[dict]) -> dict | None:
    """命中第一个事件簇配置则返回该簇 dict，否则 None。"""
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    if not text.strip():
        return None
    for cluster in clusters or []:
        if not isinstance(cluster, dict):
            continue
        keywords = cluster.get("keywords") or []
        for kw in keywords:
            if kw and re.search(re.escape(str(kw)), text, re.I):
                return cluster
    return None


def _cluster_prefer_rank(theme: str, prefer_themes: list[str]) -> int:
    """同簇内主题偏好：列表越靠前越优先；未列出的排最后。"""
    theme = (theme or "").strip()
    try:
        return prefer_themes.index(theme)
    except ValueError:
        return len(prefer_themes) + 1


def _theme_cap(theme: str, weights: dict) -> int:
    theme_max = weights.get("theme_max") or {}
    default_cap = 2
    if theme in theme_max:
        cap = int(theme_max.get(theme) or default_cap)
    else:
        cap = default_cap
    if theme == "平台物流":
        platform_max = int(weights.get("platform_logistics_max") or 1)
        cap = min(cap, platform_max)
    return max(0, cap)


def _apply_diversity(
    candidates: list[dict],
    limit: int,
    weights: dict | None = None,
    *,
    relax_bonus: int = 0,
) -> list[dict]:
    """主题配额（A）+ 事件簇去重（B）+ 标题近重复去重。

    同簇内按 cluster_prefer_themes 优先，再按 featured_score。
    已入选条目的近重复标题（同源转载）直接跳过。
    凑不满且 diversity_relax_once 时，事件簇 max 放宽 +1 再试一次。
    """
    weights = weights or load_featured_weights()
    limit = max(1, int(limit or 1))
    if not candidates:
        return []

    clusters = [
        c for c in (weights.get("event_clusters") or [])
        if isinstance(c, dict) and c.get("id")
    ]
    prefer_themes = [
        str(t) for t in (weights.get("cluster_prefer_themes") or [])
        if str(t).strip()
    ]
    if not prefer_themes:
        prefer_themes = [
            "运价舱位", "清关合规", "关税贸易", "港口突发",
            "出货风险", "海关政策", "平台物流",
        ]

    # 同簇预选：每簇最多 max(+relax) 条，按偏好主题 + 分数
    cluster_members: dict[str, list[dict]] = {}
    cluster_meta: dict[str, dict] = {}
    for row in candidates:
        cluster = _match_event_cluster(row, clusters)
        if not cluster:
            continue
        cid = str(cluster.get("id") or "").strip()
        if not cid:
            continue
        cluster_meta[cid] = cluster
        cluster_members.setdefault(cid, []).append(row)

    cluster_approved: set[str] = set()
    for cid, members in cluster_members.items():
        cluster = cluster_meta[cid]
        c_max = max(0, int(cluster.get("max") or 2) + max(0, int(relax_bonus)))
        ranked = sorted(
            members,
            key=lambda r: (
                _cluster_prefer_rank(str(r.get("theme") or ""), prefer_themes),
                -float(r.get("featured_score") or 0),
                -float(r.get("ai_score") or 0),
            ),
        )
        for row in ranked[:c_max]:
            url = str(row.get("source_url") or "").strip()
            if url:
                cluster_approved.add(url)

    theme_counts: dict[str, int] = {}
    picked: list[dict] = []
    picked_urls: set[str] = set()
    near_dup_ratio = float(weights.get("title_near_dup_ratio") or 0.72)

    for row in candidates:
        url = str(row.get("source_url") or "").strip()
        if not url or url in picked_urls:
            continue
        cluster = _match_event_cluster(row, clusters)
        if cluster and url not in cluster_approved:
            continue
        theme = str(row.get("theme") or "").strip() or "出货风险"
        if theme_counts.get(theme, 0) >= _theme_cap(theme, weights):
            continue
        title = str(row.get("title") or "")
        if any(
            _titles_near_duplicate(title, str(prev.get("title") or ""), ratio=near_dup_ratio)
            for prev in picked
        ):
            continue
        picked.append(row)
        picked_urls.add(url)
        theme_counts[theme] = theme_counts.get(theme, 0) + 1
        if len(picked) >= limit:
            break

    if (
        len(picked) < limit
        and relax_bonus == 0
        and bool(weights.get("diversity_relax_once", True))
        and clusters
    ):
        return _apply_diversity(
            candidates, limit, weights, relax_bonus=1
        )

    return picked


def build_featured_candidates(
    date: str | None = None,
    limit: int | None = None,
    *,
    screen_with_llm: bool = True,
) -> list[dict]:
    """规则打分候选；默认对短名单做一次 LLM 审核，剔除招聘/公司广告。

    审核后做主题配额 + 事件簇去重，避免大事件日同热点刷屏。
    供评分候选 Top15 与自动精选共用；手动勾选池不走此函数。
    """
    weights = load_featured_weights()
    max_candidates = limit or int(weights.get("max_candidates") or 15)
    min_theme_score = float(weights.get("min_theme_score") or 0)
    screen_limit = max(max_candidates, int(weights.get("screen_shortlist") or 20))
    # 多样性需要更大候选池，否则去重后无法回填异主题
    diversity_pool_size = max(screen_limit, max_candidates * 2, 20)
    day = date or today_local()
    raw_items = get_today_items(task_types=sorted(FEATURED_TASKS), limit=300, date=day)
    scored: list[dict] = []
    for item in raw_items:
        if not _passes_hard_filters(item, weights):
            continue
        row = score_candidate(item, weights)
        # 主题命中分过低 = 没有销售向信号，不进精选
        if float(row.get("theme_score") or 0) < min_theme_score:
            continue
        scored.append(row)

    scored.sort(
        key=lambda row: (
            row.get("featured_priority", 9),
            -float(row.get("featured_score") or 0),
            -float(row.get("ai_score") or 0),
        )
    )

    shortlist = [_candidate_payload(row) for row in scored[:screen_limit]]
    rejected: set[str] = set()
    if screen_with_llm and shortlist:
        shortlist, meta = screen_featured_candidates_with_llm(shortlist, date=day)
        rejected = {
            str(u).strip()
            for u in (meta.get("rejected") or [])
            if str(u).strip()
        }

    # 审核缩池后，从短名单之外的规则高分项回填，给多样性筛选留足候选
    pool: list[dict] = list(shortlist)
    seen = {
        str(row.get("source_url") or "").strip()
        for row in pool
        if str(row.get("source_url") or "").strip()
    }
    if len(pool) < diversity_pool_size:
        for row in scored[screen_limit:]:
            url = str(row.get("source_url") or row.get("url") or "").strip()
            if not url or url in seen or url in rejected:
                continue
            pool.append(_candidate_payload(row))
            seen.add(url)
            if len(pool) >= diversity_pool_size:
                break

    return _apply_diversity(pool, max_candidates, weights)


def _candidate_payload(item: dict) -> dict:
    task = item.get("task_type") or item.get("task") or ""
    return {
        "source_url": item.get("source_url") or item.get("url") or "",
        "title": item.get("title") or "",
        "summary": item.get("summary") or item.get("ai_summary") or "",
        "source_name": item.get("source_name") or "",
        "task_type": task,
        "task": task,
        "section": item.get("section") or classify_section(item),
        "theme": item.get("theme") or "",
        "featured_score": item.get("featured_score") or 0,
        "featured_priority": item.get("featured_priority") or 9,
        "ai_score": item.get("ai_score") or 0,
    }


def _passes_daily_ops_filters(item: dict) -> bool:
    """与 daily 行业/政策展示对齐的过滤（不含精选硬过滤 / 主题分门槛）。"""
    try:
        from routes.briefing import (
            _clean_common_summary,
            _clean_feed_title,
            _is_food_item,
            _is_low_value_policy_item,
            _is_recruitment_item,
            _is_useful_feed_item,
        )
    except Exception:
        # briefing 不可用时仅做最小可用检查，避免池子整体失败
        title = str(item.get("title") or "").strip()
        summary = str(item.get("summary") or item.get("ai_summary") or "").strip()
        url = str(item.get("source_url") or item.get("url") or "").strip()
        return bool(title and url and url != "#" and len(summary) >= 30)

    title = _clean_feed_title(item.get("title") or "")
    summary = str(item.get("summary") or item.get("ai_summary") or item.get("body_text") or "")
    summary = _clean_common_summary(summary, title)
    source_url = str(item.get("source_url") or item.get("url") or "").strip()
    if not title or not source_url or source_url == "#":
        return False
    if not _is_useful_feed_item(title, source_url):
        return False
    if len(summary) < 30:
        return False
    if _is_recruitment_item(title, summary, source_url):
        return False
    if _is_food_item(title, summary, source_url):
        return False
    if _is_low_value_policy_item(item):
        return False
    return True


def build_featured_pool_from_items(
    raw_items: list[dict], *, already_filtered: bool = False
) -> list[dict]:
    """把条目列表转成勾选池（不标注精选 excluded）。

    already_filtered=True：入参来自 get_logistics，已经过 daily 口径过滤与清洗
    （食品/招聘/低价值政策/摘要质量/噪音清理/标题截断）。此时不再二次过滤
    或二次清洗——否则 _clean_common_summary 会按截断后的 title 误删 summary
    开头，导致 len<30 误杀，出现「池子比 daily 少条目」的不一致。

    already_filtered=False：入参来自 get_today_items（原始 DB，未过滤）。此时
    走 _passes_daily_ops_filters 模拟 daily 过滤，保证回退路径与 daily 口径一致。
    """
    weights = load_featured_weights()
    scored: list[dict] = []
    seen: set[str] = set()
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        task = item.get("task_type") or item.get("task") or ""
        if task not in FEATURED_TASKS:
            continue
        url = str(item.get("source_url") or item.get("url") or "").strip()
        if not url or url == "#" or url in seen:
            continue
        if not already_filtered and not _passes_daily_ops_filters(item):
            continue
        seen.add(url)
        row = score_candidate(item, weights)
        scored.append(row)

    scored.sort(
        key=lambda r: (
            -float(r.get("featured_score") or 0),
            -float(r.get("ai_score") or 0),
            r.get("source_url") or "",
        )
    )
    # 与 daily 对齐：池内均可勾选，不再标记「被规则排除」
    return [
        _candidate_payload(r) | {"excluded": False, "exclude_reason": ""}
        for r in scored
    ]


def build_featured_pool(date: str | None = None, limit: int = 300) -> list[dict]:
    """全量行业/政策勾选池，与 daily 行业动态+政策动态可见内容对齐。

    - 仅含 FEATURED_TASKS（行业 3 + 政策 2），不含百科/科技；
    - 过滤口径与 daily logistics 一致（食品/招聘/低价值政策/摘要质量）；
    - 不做精选硬过滤/主题分门槛，不置灰「被规则排除」；
    - 按 featured_score 降序，便于人工优先看到高分条目。
    """
    day = date or today_local()
    raw_items = get_today_items(task_types=sorted(FEATURED_TASKS), limit=limit, date=day)
    return build_featured_pool_from_items(raw_items, already_filtered=False)


def load_featured_store(date: str | None = None) -> dict | None:
    path = featured_path(date)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def list_recent_finalized_dates(days: int = 3) -> list[str]:
    """列出最近 `days` 天里「已定稿且有条目」的精选日期（含今天，倒序）。

    用于前端「前三天历史」按钮：只列出真正有成品可看的日期，避免点开是空。
    """
    from datetime import datetime as _dt, timedelta

    days = max(1, min(int(days or 3), 30))
    try:
        today = _dt.strptime(today_local(), "%Y-%m-%d").date()
    except ValueError:
        return []
    out: list[str] = []
    for i in range(days):
        day = (today - timedelta(days=i)).strftime("%Y-%m-%d")
        store = load_featured_store(day)
        if store and store.get("finalized") and (store.get("items") or []):
            out.append(day)
    return out


def _featured_push_fingerprint(payload: dict) -> str:
    """用于判断精选是否「有变动」；变动才推企微。"""
    items = payload.get("items") or []
    parts = [
        str(bool(payload.get("finalized"))),
        str(payload.get("source") or ""),
        str(len(items)),
    ]
    for it in items:
        if not isinstance(it, dict):
            continue
        parts.extend([
            str(it.get("source_url") or "").strip(),
            str(it.get("title") or "").strip(),
            str(it.get("what_happened") or "")[:240],
            str(it.get("impact") or "")[:240],
        ])
    return "|".join(parts)


def save_featured_store(payload: dict, date: str | None = None) -> dict:
    import os
    import tempfile

    day = date or today_local()
    path = featured_path(day)
    path.parent.mkdir(parents=True, exist_ok=True)
    prev = load_featured_store(day) or {}
    payload = {
        **payload,
        "date": day,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    fd, tmp_name = tempfile.mkstemp(prefix="featured_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    # 有实质变动且有条目才推；空候选清空不推，避免「无精选」刷屏
    if (
        payload.get("items")
        and _featured_push_fingerprint(payload) != _featured_push_fingerprint(prev)
    ):
        try:
            from smoke_notify import schedule_smoke_notify

            src = payload.get("source") or "auto"
            if src == "manual":
                schedule_smoke_notify("精选更新（manual）")
            elif src == "auto" and payload.get("finalized"):
                # 08:30 早报常在定稿前（抓取+排版约 14:00 完成），定稿后补推内容早报
                schedule_smoke_notify("精选更新（auto）")
        except Exception:
            pass
    return payload


def _rule_based_featured(date: str | None = None) -> list[dict]:
    max_items = int(load_featured_weights().get("max_items") or 5)
    candidates = build_featured_candidates(date=date, limit=max_items)
    items = []
    for row in candidates:
        items.append({
            **_candidate_payload(row),
            "what_happened": "",
            "impact": "",
            "finalized": False,
            "llm_ok": False,
        })
    return items


def _lookup_today_items_by_urls(urls: list[str], date: str | None = None) -> dict[str, dict]:
    """按 url 查条目：优先当日入库，未命中再按 source_url 全库回退（含 fallback 补位稿）。"""
    wanted = {u.strip() for u in urls if u and u.strip()}
    if not wanted:
        return {}
    day = date or today_local()
    raw_items = get_today_items(task_types=sorted(FEATURED_TASKS), limit=300, date=day)
    found: dict[str, dict] = {}
    for item in raw_items:
        url = (item.get("source_url") or item.get("url") or "").strip()
        if url in wanted and url not in found:
            found[url] = item
    for url in wanted:
        if url in found:
            continue
        fallback = get_item_by_url(url)
        if not fallback:
            continue
        task = fallback.get("task_type") or fallback.get("task") or ""
        if task not in FEATURED_TASKS:
            continue
        found[url] = fallback
    return found


def _strip_json_fence(content: str) -> str:
    text = (content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _body_excerpt(item: dict, max_chars: int = 1800) -> str:
    body = str(item.get("body_text") or "").strip()
    summary = str(item.get("summary") or item.get("ai_summary") or "").strip()
    text = body or summary
    try:
        from routes.scrape import strip_reading_meta

        text = strip_reading_meta(text)
    except Exception:
        pass
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= max_chars:
        return text
    cut = text[:max_chars]
    for sep in ("。", "！", "？", ".", " "):
        pos = cut.rfind(sep)
        if pos > max_chars * 0.55:
            return cut[: pos + 1]
    return cut + "…"


def format_featured_item_with_llm(item: dict) -> dict:
    llm_config = load_llm_config()
    api_key = str(llm_config.get("api_key") or "")
    if not api_key or api_key == "***":
        return _fallback_featured_item(item, llm_error="LLM 未配置")

    try:
        from routes.llm import get_llm_client
    except Exception as exc:
        return _fallback_featured_item(item, llm_error=str(exc))

    client = get_llm_client()
    if client is None:
        return _fallback_featured_item(item, llm_error="LLM 客户端不可用")

    title = str(item.get("title") or "").strip()
    source_name = str(item.get("source_name") or "").strip()
    source_url = str(item.get("source_url") or item.get("url") or "").strip()
    body_excerpt = _body_excerpt(item)

    system_prompt = (
        "你是百运网晨间精选编辑，面向跨境物流销售与客服。"
        "只基于原文提炼核心事实，不编造、不营销话术。"
        "文案要整洁、短句、可扫读。输出严格 JSON，不要 markdown。"
    )
    user_prompt = (
        "请把下面情报整理成晨间精选卡片，输出 JSON：\n"
        "{\n"
        '  "title": "18-32字，有主语，去掉感叹号堆砌与「注意/分享至」等噪音",\n'
        '  "what_happened": "1-2句核心事实：谁/哪条航线或政策/发生了什么变化",\n'
        '  "impact": "1-2句业务影响：出货、清关、运价、舱位、时效或客户沟通；不确定写「需结合原文人工确认」",\n'
        '  "theme": "清关合规|海关政策|关税贸易|运价舱位|港口突发|平台物流|出货风险"\n'
        "}\n\n"
        f"来源：{source_name}\n"
        f"链接：{source_url}\n"
        f"原标题：{title}\n"
        f"正文：{body_excerpt}"
    )

    try:
        response = client.chat.completions.create(
            model=llm_config.get("model", "deepseek-chat"),
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.1,
            max_tokens=min(int(llm_config.get("max_tokens", 2048)), 700),
        )
        content = _strip_json_fence(response.choices[0].message.content or "")
        result = json.loads(content)
    except Exception as exc:
        return _fallback_featured_item(item, llm_error=str(exc))

    if not isinstance(result, dict):
        return _fallback_featured_item(item, llm_error="LLM 返回格式无效")

    out_title = str(result.get("title") or title).strip() or title
    what_happened = str(result.get("what_happened") or "").strip()
    impact = str(result.get("impact") or "").strip()
    theme = str(result.get("theme") or item.get("theme") or "出货风险").strip()
    if theme not in _VALID_THEMES:
        theme = str(item.get("theme") or "出货风险")

    if len(_CJK_RE.findall(f"{what_happened}{impact}")) < 12:
        return _fallback_featured_item(item, llm_error="LLM 输出过短")

    return {
        **_candidate_payload(item),
        "title": out_title[:80],
        "what_happened": what_happened[:320],
        "impact": impact[:320],
        "theme": theme,
        "summary": what_happened,
        "llm_ok": True,
        "finalized": True,
    }


def _fallback_featured_item(item: dict, llm_error: str = "") -> dict:
    title = str(item.get("title") or "").strip()
    summary = str(item.get("summary") or item.get("ai_summary") or "").strip()
    return {
        **_candidate_payload(item),
        "title": title,
        "what_happened": summary[:320] if summary else title,
        "impact": "影响需结合原文人工确认。",
        "summary": summary,
        "llm_ok": False,
        "llm_error": llm_error,
        "finalized": True,
    }


def _reusable_featured_item(prev: dict | None) -> dict | None:
    """已定稿条目可复用的条件：有 url、标题、发生了什么。"""
    if not prev or not isinstance(prev, dict):
        return None
    url = str(prev.get("source_url") or "").strip()
    title = str(prev.get("title") or "").strip()
    what = str(prev.get("what_happened") or "").strip()
    if not url or not title or not what:
        return None
    out = dict(prev)
    out["finalized"] = True
    out["reused"] = True
    return out


def _backfill_push_items(
    items: list[dict],
    *,
    date: str,
    push_max: int,
    use_llm: bool,
    weights: dict,
    prev_items: list[dict] | None = None,
    manual_urls: set[str] | None = None,
    force_llm: bool = False,
) -> tuple[list[dict], int, int]:
    """人工定稿不足 push_max 时补推送条目。

    先复用 prev store 中不在本次勾选里的补位条，缺口再从候选 LLM 排版。
    返回 (items, fresh_count, reused_count)。
    """
    if len(items) >= push_max:
        return items, 0, 0

    manual = manual_urls or set()
    existing_urls = {
        str(it.get("source_url") or "").strip()
        for it in items
        if str(it.get("source_url") or "").strip()
    }
    reused = 0
    near_dup_ratio = float(weights.get("title_near_dup_ratio") or 0.68)
    if not force_llm and prev_items:
        for prev in prev_items:
            if len(items) >= push_max:
                break
            url = str(prev.get("source_url") or "").strip()
            if not url or url in existing_urls or url in manual:
                continue
            cached = _reusable_featured_item(prev)
            if cached is None:
                continue
            if use_llm and not prev.get("llm_ok"):
                continue
            if _is_near_dup_of_picked(cached, items, ratio=near_dup_ratio):
                continue
            items.append(cached)
            existing_urls.add(url)
            reused += 1

    need = push_max - len(items)
    if need <= 0:
        return items, 0, reused

    candidates = build_featured_candidates(
        date=date,
        limit=max(push_max * 2, int(weights.get("max_candidates") or 15)),
        screen_with_llm=True,
    )
    fresh = 0
    for row in candidates:
        if fresh >= need:
            break
        url = str(row.get("source_url") or "").strip()
        if not url or url in existing_urls:
            continue
        if not _passes_hard_filters(row, weights):
            continue
        scored = score_candidate(row, weights)
        if use_llm:
            formatted = format_featured_item_with_llm(scored)
            if not formatted.get("llm_ok"):
                continue
        else:
            formatted = _fallback_featured_item(scored)
        if _is_near_dup_of_picked(formatted, items, ratio=near_dup_ratio):
            continue
        items.append(formatted)
        existing_urls.add(url)
        fresh += 1
    return items, fresh, reused


def finalize_featured(
    source_urls: list[str],
    date: str | None = None,
    use_llm: bool = True,
    source: str = "manual",
    bypass_filters: bool = False,
    force_llm: bool = False,
    max_items: int | None = None,
) -> dict:
    """定稿今日精选。

    默认增量：同一天已定稿且 url 未变的条目复用旧 LLM 结果，只对新 url 调 DeepSeek。
    force_llm=True 时整批重新排版（忽略复用）。
    网页展示 Top5；推送 Top8。人工定稿 5 条后自动从候选补 3 条 LLM 排版。
    """
    weights = load_featured_weights()
    display_max = get_display_max_items(weights)
    push_max = get_push_max_items(weights)
    platform_max = int(weights.get("platform_logistics_max") or 1)
    near_dup_ratio = float(weights.get("title_near_dup_ratio") or 0.68)
    day = date or today_local()
    src = source if source in ("manual", "auto") else "manual"
    if max_items is not None:
        target = max(1, min(int(max_items), push_max))
    elif src == "auto":
        target = push_max
    else:
        target = display_max
    urls = []
    for url in source_urls:
        u = (url or "").strip()
        if u and u not in urls:
            urls.append(u)
    # 自动定稿多留候选池：规则近重复跳过 + LLM 整批判重后仍尽量凑满 target
    dedupe_max = max(2, int(weights.get("llm_dedupe_max_items") or 16))
    pool_cap = (
        min(dedupe_max, max(target * 2, target + 4))
        if src == "auto"
        else target
    )
    url_pool = urls[:pool_cap]
    manual_url_set = set(urls[:target] if src == "manual" else urls)
    # 自动：先多收再整批 LLM 判重；人工：先收勾选条数，补位后再判重
    collect_limit = pool_cap if src == "auto" else target

    prev_items: list[dict] = []
    with _featured_lock:
        if not force_llm:
            prev_store = load_featured_store(day)
            if prev_store and prev_store.get("finalized"):
                prev_items = [
                    it for it in (prev_store.get("items") or [])
                    if isinstance(it, dict)
                ]
    prev_by_url: dict[str, dict] = {}
    for it in prev_items:
        u = str(it.get("source_url") or "").strip()
        if u:
            prev_by_url[u] = it

    lookup = _lookup_today_items_by_urls(url_pool, date=day)
    items: list[dict] = []
    missing: list[str] = []
    skipped_near_dup_urls: list[str] = []
    platform_count = 0
    reused = 0
    llm_fresh = 0
    for url in url_pool:
        if len(items) >= collect_limit:
            break
        raw = lookup.get(url)
        if not raw:
            missing.append(url)
            continue
        if not bypass_filters and not _passes_hard_filters(raw, weights):
            missing.append(url)
            continue
        scored = score_candidate(raw, weights)
        if not bypass_filters and scored.get("theme") == "平台物流":
            if platform_count >= platform_max:
                missing.append(url)
                continue
            platform_count += 1

        cached = None if force_llm else _reusable_featured_item(prev_by_url.get(url))
        if cached is not None:
            if _is_near_dup_of_picked(cached, items, ratio=near_dup_ratio):
                skipped_near_dup_urls.append(url)
                continue
            items.append(cached)
            reused += 1
            continue

        if use_llm:
            formatted = format_featured_item_with_llm(scored)
        else:
            formatted = _fallback_featured_item(scored)
        if _is_near_dup_of_picked(formatted, items, ratio=near_dup_ratio):
            skipped_near_dup_urls.append(url)
            continue
        items.append(formatted)
        llm_fresh += 1

    selected_count = len(items)
    push_backfill_count = 0
    push_backfill_reused = 0
    if src == "manual" and len(items) < push_max:
        items, push_backfill_count, push_backfill_reused = _backfill_push_items(
            items,
            date=day,
            push_max=push_max,
            use_llm=use_llm,
            weights=weights,
            prev_items=prev_items,
            manual_urls=manual_url_set,
            force_llm=force_llm,
        )
        reused += push_backfill_reused
        llm_fresh += push_backfill_count

    if skipped_near_dup_urls:
        _log.info(
            "精选排版跳过近重复 date=%s skipped=%d urls=%s",
            day,
            len(skipped_near_dup_urls),
            skipped_near_dup_urls[:5],
        )

    llm_dedupe_drops: list[dict] = []
    store_cap = push_max if src == "manual" else target
    if use_llm and bool(weights.get("llm_dedupe_enabled", True)):
        items, llm_dedupe_drops = llm_dedupe_featured_batch(items, weights=weights)
    items = items[:store_cap]
    # selected_count 保持补位前条数（1462 行），不随 LLM 判重/截断改写

    payload = {
        "date": day,
        "finalized": True,
        "finalized_at": datetime.now(timezone.utc).isoformat(),
        "source": src,
        "items": items,
        "missing_urls": missing,
        "skipped_near_dup_urls": skipped_near_dup_urls,
        "llm_dedupe_drops": llm_dedupe_drops,
        "selected_count": selected_count,
        "reused_count": reused,
        "llm_fresh_count": llm_fresh,
        "push_backfill_count": push_backfill_count,
        "push_backfill_reused": push_backfill_reused,
        "force_llm": bool(force_llm),
        "display_max_items": display_max,
        "push_max_items": push_max,
    }
    with _featured_lock:
        save_featured_store(payload, date=day)
    return payload


def is_manual_featured(date: str | None = None) -> bool:
    store = load_featured_store(date)
    return bool(
        store
        and store.get("finalized")
        and store.get("source") == "manual"
        and store.get("items")
    )


def auto_format_featured(date: str | None = None, *, force: bool = False) -> dict:
    """规则打分 Top8 后自动过 DeepSeek 排版。人工定稿优先，不被自动覆盖。"""
    day = date or today_local()
    store = load_featured_store(day)
    if not force and is_manual_featured(day):
        _log.info("今日精选已人工定稿，跳过自动排版 date=%s", day)
        return {
            **store,
            "skipped": True,
            "skip_reason": "manual_finalized",
        }

    push_max = get_push_max_items()
    # 多取候选，供 LLM 排版后近重复跳过时回填
    candidates = build_featured_candidates(
        date=day, limit=max(push_max * 2, 12)
    )
    urls = [
        str(row.get("source_url") or "").strip()
        for row in candidates
        if str(row.get("source_url") or "").strip()
    ]
    if not urls:
        _log.warning("自动精选无候选 date=%s", day)
        if store and store.get("items"):
            return {**store, "skipped": True, "skip_reason": "no_candidates"}
        # 抓取未完成时不写空盘，避免误触发推送或覆盖状态
        return {
            "date": day,
            "finalized": False,
            "source": "auto",
            "items": [],
            "missing_urls": [],
            "skipped": True,
            "skip_reason": "no_candidates",
        }

    _log.info("自动精选排版开始 date=%s urls=%d force=%s", day, len(urls), force)
    result = finalize_featured(
        urls,
        date=day,
        use_llm=True,
        source="auto",
        force_llm=force,
        max_items=push_max,
    )
    llm_ok = sum(1 for item in (result.get("items") or []) if item.get("llm_ok"))
    _log.info(
        "自动精选排版完成 date=%s items=%d llm_ok=%d",
        day,
        len(result.get("items") or []),
        llm_ok,
    )
    return result


def get_featured_push_top(date: str | None = None, limit: int | None = None) -> dict:
    """推送专用：读已定稿 store 的前 N 条（与网页同一套 LLM 排版）。"""
    day = date or today_local()
    store = load_featured_store(day)
    if not (store and store.get("finalized")):
        return {
            "date": day,
            "items": [],
            "total": 0,
            "finalized": False,
            "source": store.get("source") if store else "",
        }
    push_max = get_push_max_items()
    n = max(1, min(int(limit or push_max), push_max))
    items = store.get("items") or []
    sliced = items[:n]
    return {
        "date": day,
        "items": sliced,
        "total": len(sliced),
        "finalized": True,
        "source": store.get("source") or "auto",
    }


def get_featured_response(date: str | None = None) -> dict:
    day = date or today_local()
    store = load_featured_store(day)
    if store and store.get("finalized") and store.get("items"):
        items = store.get("items") or []
        return {
            "date": day,
            "items": items[: get_display_max_items()],
            "total": len(items),
            "finalized": True,
            "source": store.get("source") or "manual",
            "updated_at": store.get("updated_at") or store.get("finalized_at") or "",
        }

    rule_items = _rule_based_featured(day)
    return {
        "date": day,
        "items": rule_items,
        "total": len(rule_items),
        "finalized": False,
        "source": "rules",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "needs_auto_format": True,
    }
