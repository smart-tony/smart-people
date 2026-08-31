"""Admin 分片广播编排。

按部门或用户名单切片，每片先发 text 正文、再发 template_card 入口卡片。
支持 dry-run、急停（abort 文件）、失败报告。
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from notifiers.admin_push import (
    AdminClient,
    AdminError,
    build_daily_card_payload,
    build_daily_text_payload,
)


def _env(key: str, default: str = "") -> str:
    return (os.getenv(key) or default).strip()


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key) or default)
    except ValueError:
        return default


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _runs_dir() -> Path:
    d = Path(os.getenv("BROADCAST_RUNS_DIR") or "backend/data/broadcast_runs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state_path(date: str) -> Path:
    return _runs_dir() / f"{date}.json"


def _load_state(date: str) -> dict:
    p = _state_path(date)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"date": date, "status": "idle", "slices": [], "abort": False}


def _save_state(date: str, state: dict) -> None:
    p = _state_path(date)
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def request_abort(date: str) -> None:
    state = _load_state(date)
    state["abort"] = True
    _save_state(date, state)


def is_aborted(date: str) -> bool:
    return bool(_load_state(date).get("abort"))


def _parse_depts(value: str) -> list[str]:
    return [d.strip() for d in value.split(",") if d.strip()]


def _parse_ids(value: str) -> list[str]:
    return [d.strip() for d in value.split(",") if d.strip()]


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def resolve_banner_path(banner_path: str = "") -> Path | None:
    """解析横幅路径；默认 static/morning-card-banner.png（宽高比 2.25）。"""
    candidates: list[Path] = []
    raw = (banner_path or _env("PUBLISH_BANNER_PATH") or "static/morning-card-banner.png").strip()
    p = Path(raw)
    candidates.append(p)
    if not p.is_absolute():
        candidates.append(_repo_root() / p)
        candidates.append(_repo_root() / "static" / "morning-card-banner.png")
        candidates.append(_repo_root() / "static" / "morning-push-banner.png")
    for c in candidates:
        if c.is_file():
            return c
    return None


def resolve_slices(scope: str, *, test_ids: list[str], prod_depts: list[str], prod_ids: list[str], chunk_size: int) -> list[dict]:
    """返回 [{scope, targets, selected_depts, label}] 列表。"""
    slices: list[dict] = []
    if scope == "test":
        for tid in test_ids:
            slices.append({"target_scope": "user", "targets": [tid], "selected_depts": [], "label": f"test:{tid}"})
    elif scope == "prod":
        for dept in prod_depts:
            slices.append({"target_scope": "dept", "targets": [], "selected_depts": [dept], "label": f"dept:{dept}"})
        if prod_ids:
            for i in range(0, len(prod_ids), chunk_size):
                chunk = prod_ids[i : i + chunk_size]
                slices.append({"target_scope": "user", "targets": chunk, "selected_depts": [], "label": f"user:{i}-{i+len(chunk)}"})
    elif scope == "all":
        # 运小星 Admin target_scope=all：登记用户全员（服务端展开，内置节流）
        slices.append({"target_scope": "all", "targets": [], "selected_depts": [], "label": "all"})
    return slices


def run_daily_broadcast(
    *,
    scope: str = "test",
    featured_items: list[dict] | None = None,
    tech_items: list[dict] | None = None,
    date_str: str = "",
    daily_url: str = "",
    banner_path: str = "",
    dry_run: bool = False,
    confirm_prod: bool = False,
) -> dict:
    """执行一次广播。返回报告 dict。"""
    featured_items = featured_items or []
    tech_items = tech_items or []
    date_str = date_str or _today()

    base_url = _env("PUBLISH_ADMIN_BASE_URL")
    username = _env("PUBLISH_ADMIN_USER")
    password = _env("PUBLISH_ADMIN_PASSWORD")
    daily_url = daily_url or _env("PUBLISH_DAILY_URL", "http://morning.by56.com/daily")
    banner_file = resolve_banner_path(banner_path)
    chunk_size = _env_int("PUBLISH_CHUNK_SIZE", 80)
    chunk_interval = _env_int("PUBLISH_CHUNK_INTERVAL_SECONDS", 3)

    test_ids = _parse_ids(_env("PUBLISH_TEST_USER_IDS", _env("PUBLISH_DEFAULT_USER_ID", "")))
    prod_depts = _parse_depts(_env("PUBLISH_PROD_DEPT_IDS", ""))
    prod_ids = _parse_ids(_env("PUBLISH_PROD_USER_IDS", ""))

    if scope in ("prod", "all") and not confirm_prod:
        return {"ok": False, "error": f"{scope} 需 --confirm-prod 确认"}

    slices = resolve_slices(scope, test_ids=test_ids, prod_depts=prod_depts, prod_ids=prod_ids, chunk_size=chunk_size)
    if not slices:
        return {"ok": False, "error": f"scope={scope} 无受众（test_ids={test_ids}, prod_depts={prod_depts}, prod_ids={prod_ids}）"}

    report: dict[str, Any] = {
        "date": date_str,
        "scope": scope,
        "dry_run": dry_run,
        "daily_url": daily_url,
        "slices": slices,
        "results": [],
        "ok": True,
        "error": "",
    }

    report["banner_path"] = str(banner_file) if banner_file else ""
    text_preview = build_daily_text_payload(
        featured_items, tech_items, date_str=date_str, daily_url=daily_url,
    )
    report["text_preview"] = text_preview

    if dry_run:
        report["message"] = "dry-run：不登录不发消息，仅展示分片与文案预览"
        if not banner_file:
            report["warnings"] = ["未找到横幅图片 static/morning-card-banner.png"]
        return report

    if not base_url or not username or not password:
        return {"ok": False, "error": "PUBLISH_ADMIN_BASE_URL / USER / PASSWORD 未配置"}
    if not banner_file:
        return {"ok": False, "error": "未找到卡片横幅图，请放置 static/morning-card-banner.png 或设置 PUBLISH_BANNER_PATH"}

    state = _load_state(date_str)
    state["status"] = "running"
    state["abort"] = False
    state["scope"] = scope
    _save_state(date_str, state)

    client = AdminClient(base_url, username, password)
    try:
        client.login()
    except AdminError as e:
        state["status"] = "failed"
        _save_state(date_str, state)
        return {"ok": False, "error": f"登录失败: {e}"}

    try:
        up = client.upload_media(banner_file)
        banner_url = (up.get("url") or "").strip()
        if not banner_url:
            raise AdminError(f"上传成功但未返回 url: {up}")
        report["banner_url"] = banner_url
    except AdminError as e:
        state["status"] = "failed"
        _save_state(date_str, state)
        return {"ok": False, "error": f"横幅上传失败（卡片必须带图）: {e}"}

    text_payload = text_preview
    card_payload = build_daily_card_payload(
        daily_url=daily_url,
        banner_url=banner_url,
        date_str=date_str,
        featured_count=len(featured_items[:8]),
        tech_count=len(tech_items[:4]),
    )
    report["card_payload"] = {
        "card_type": card_payload.get("card_type"),
        "title": card_payload["main_title"]["title"],
        "desc": card_payload["main_title"]["desc"],
        "has_image": bool(card_payload.get("card_image", {}).get("url")),
        "url": daily_url,
    }

    wait_timeout = 1200 if scope == "all" else 180

    for idx, slc in enumerate(slices):
        if is_aborted(date_str):
            state["status"] = "aborted"
            _save_state(date_str, state)
            report["ok"] = False
            report["error"] = "已急停"
            break

        label = slc["label"]
        slice_result: dict[str, Any] = {"label": label, "text": None, "card": None}

        try:
            text_resp = client.send(
                msg_type="text", payload=text_payload,
                target_scope=slc["target_scope"],
                targets=slc["targets"], selected_depts=slc["selected_depts"],
            )
            text_batch = text_resp.get("batch_id", "")
            slice_result["text"] = {"batch_id": text_batch, "total": text_resp.get("total_count")}
            if text_batch:
                text_final = client.wait_batch(text_batch, timeout_s=wait_timeout)
                slice_result["text"]["status"] = text_final.get("status")
                slice_result["text"]["success"] = text_final.get("success_count")
                slice_result["text"]["fail"] = text_final.get("fail_count")
        except AdminError as e:
            slice_result["text"] = {"error": str(e)}

        time.sleep(chunk_interval)

        if is_aborted(date_str):
            state["status"] = "aborted"
            _save_state(date_str, state)
            report["ok"] = False
            report["error"] = "已急停（卡片未发）"
            report["results"].append(slice_result)
            break

        try:
            card_resp = client.send(
                msg_type="template_card", payload=card_payload,
                target_scope=slc["target_scope"],
                targets=slc["targets"], selected_depts=slc["selected_depts"],
            )
            card_batch = card_resp.get("batch_id", "")
            slice_result["card"] = {"batch_id": card_batch, "total": card_resp.get("total_count")}
            if card_batch:
                card_final = client.wait_batch(card_batch, timeout_s=wait_timeout)
                slice_result["card"]["status"] = card_final.get("status")
                slice_result["card"]["success"] = card_final.get("success_count")
                slice_result["card"]["fail"] = card_final.get("fail_count")
        except AdminError as e:
            slice_result["card"] = {"error": str(e)}

        report["results"].append(slice_result)
        state["slices"] = report["results"]
        _save_state(date_str, state)

        if idx < len(slices) - 1:
            time.sleep(chunk_interval)

    state["status"] = "completed" if report["ok"] else "failed"
    state["slices"] = report["results"]
    _save_date = date_str
    _save_state(_save_date, state)
    return report
