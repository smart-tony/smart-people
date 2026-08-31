import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

for key in list(os.environ):
    if key.lower() in ("http_proxy", "https_proxy", "all_proxy", "no_proxy") or key.lower().endswith("_proxy"):
        os.environ.pop(key, None)

import settings  # noqa: F401
from featured import get_featured_push_top
from notifiers import wecom
from notifiers.wecom import send_daily_push

DATE = "2026-07-23"
FEATURED_LIMIT = 8
TECH_LIMIT = 4

webhook = (os.getenv("WECOM_WEBHOOK_URL_DAILY") or os.getenv("WECOM_WEBHOOK_URL") or "").strip()
if not webhook:
    print(json.dumps({"success": False, "errcode": None, "errmsg": "WECOM_WEBHOOK_URL_DAILY / WECOM_WEBHOOK_URL 均未配置", "featured_count_pushed": 0, "tech_count_pushed": 0}, ensure_ascii=False))
    raise SystemExit(1)

push_top = get_featured_push_top(date=DATE, limit=FEATURED_LIMIT)
if not push_top.get("finalized"):
    print(json.dumps({"success": False, "errcode": None, "errmsg": "今日精选尚未定稿，跳过推送", "featured_count_pushed": 0, "tech_count_pushed": 0}, ensure_ascii=False))
    raise SystemExit(1)

featured_for_push = (push_top.get("items") or [])[:FEATURED_LIMIT]
cache = json.loads((ROOT / "data" / "ai_cache.json").read_text(encoding="utf-8"))
tech_for_push = (cache.get("items") or [])[:TECH_LIMIT]

wecom_resp = {}
_orig = wecom.send_wecom

def _cap(webhook_url, markdown_content, *, timeout=10):
    resp = _orig(webhook_url, markdown_content, timeout=timeout)
    wecom_resp.clear()
    wecom_resp.update(resp if isinstance(resp, dict) else {})
    return resp

wecom.send_wecom = _cap
try:
    result = send_daily_push(webhook, featured_for_push, tech_for_push, date_str=DATE, daily_url=(os.getenv("SMOKE_DAILY_URL") or "").strip(), featured_limit=FEATURED_LIMIT, tech_limit=TECH_LIMIT, send_news=False)
finally:
    wecom.send_wecom = _orig

errcode = wecom_resp.get("errcode")
errmsg = wecom_resp.get("errmsg", "")
ok = (result.get("markdown") is True or errcode in (0, None)) and not result.get("errors")
print(json.dumps({"success": bool(ok), "errcode": errcode, "errmsg": errmsg or ((result.get("errors") or [""])[0] if not ok else "ok"), "featured_count_pushed": len(featured_for_push), "tech_count_pushed": len(tech_for_push)}, ensure_ascii=False))
