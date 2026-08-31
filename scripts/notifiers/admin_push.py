"""运小星 Admin 推送客户端。

Admin 后端在 /root/BaiYun_Agent，公开地址 http://bot.by56.com:8000/admin。
本模块只做 HTTP 客户端：登录、上传横幅、发消息、查批次，不含编排逻辑。
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from .wecom import with_utm  # 包内导入（作为 notifiers.admin_push 时）
except ImportError:  # 脚本直跑时 notifiers 在 sys.path，退化为同级导入
    from wecom import with_utm


class AdminError(RuntimeError):
    pass


class AdminClient:
    """运小星 Admin API 客户端。"""

    def __init__(
        self,
        base_url: str,
        username: str,
        password: str,
        *,
        timeout: int = 15,
    ):
        self.base_url = (base_url or "").rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self._token: str | None = None

    @property
    def api_base(self) -> str:
        return f"{self.base_url}/api"

    def _post_json(self, path: str, body: Any, *, auth: bool = True) -> dict:
        url = f"{self.api_base}/{path.lstrip('/')}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if auth:
            if not self._token:
                raise AdminError("未登录，请先 login()")
            headers["Authorization"] = f"Bearer {self._token}"
        req = urllib.request.Request(url, data=data, headers=headers, method="POST")
        return self._do(req)

    def _get_json(self, path: str, *, auth: bool = True) -> dict:
        url = f"{self.api_base}/{path.lstrip('/')}"
        headers = {}
        if auth:
            if not self._token:
                raise AdminError("未登录，请先 login()")
            headers["Authorization"] = f"Bearer {self._token}"
        req = urllib.request.Request(url, headers=headers, method="GET")
        return self._do(req)

    def _do(self, req: urllib.request.Request) -> dict:
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            raise AdminError(f"HTTP {e.code} {req.full_url}: {raw[:500]}") from e
        except urllib.error.URLError as e:
            raise AdminError(f"网络错误 {req.full_url}: {e}") from e
        if not raw:
            return {}
        try:
            return json.loads(raw)
        except json.JSONDecodeError as e:
            raise AdminError(f"响应非 JSON: {raw[:300]}") from e

    def login(self) -> str:
        resp = self._post_json(
            "/login",
            {"username": self.username, "password": self.password},
            auth=False,
        )
        token = resp.get("token")
        if not token:
            raise AdminError(f"登录失败，未返回 token: {resp}")
        self._token = token
        return token

    def health(self) -> dict:
        return self._get_json("/health", auth=False)

    def list_users(self, *, page: int = 1, size: int = 1000, q: str = "") -> dict:
        params = f"page={page}&size={size}"
        if q:
            params += f"&q={urllib.parse.quote(q)}"
        return self._get_json(f"/users?{params}")

    def list_departments(self) -> list[str]:
        """从用户列表推导部门名（与前端 Send.vue 一致）。"""
        resp = self.list_users(size=1000)
        items = resp.get("items") or []
        seen: list[str] = []
        for it in items:
            dept = (it.get("department") or "").strip()
            if dept and dept not in seen:
                seen.append(dept)
        return seen

    def upload_media(self, file_path: Path) -> dict:
        url = f"{self.api_base}/medias/upload"
        if not file_path.is_file():
            raise AdminError(f"文件不存在: {file_path}")
        boundary = f"----admin{int(time.time() * 1000)}"
        body = bytearray()
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="file"; filename="{file_path.name}"\r\n'.encode()
        )
        body.extend(b"Content-Type: application/octet-stream\r\n\r\n")
        body.extend(file_path.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode())
        headers = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        req = urllib.request.Request(url, data=bytes(body), headers=headers, method="POST")
        return self._do(req)

    def send(
        self,
        *,
        msg_type: str,
        payload: Any,
        target_scope: str,
        targets: list[str] | None = None,
        selected_depts: list[str] | None = None,
    ) -> dict:
        body: dict[str, Any] = {
            "msg_type": msg_type,
            "payload": payload,
            "target_scope": target_scope,
            "targets": targets or [],
            "selected_depts": selected_depts or [],
        }
        return self._post_json("/send", body)

    def get_batch(self, batch_id: str) -> dict:
        return self._get_json(f"/push-batches/{batch_id}")

    def wait_batch(self, batch_id: str, *, timeout_s: int = 180, interval: float = 1.5) -> dict:
        terminal = {"completed", "partial_failed", "failed", "revoked", "partial_revoked"}
        deadline = time.time() + timeout_s
        last: dict = {}
        while time.time() < deadline:
            try:
                last = self.get_batch(batch_id)
            except (TimeoutError, AdminError) as exc:
                # 查批次偶发超时/瞬时 5xx，不中断整轮广播
                msg = str(exc)
                if "timed out" in msg.lower() or "Timeout" in type(exc).__name__ or "HTTP 5" in msg:
                    time.sleep(interval)
                    continue
                raise
            status = last.get("status", "")
            if status in terminal:
                return last
            time.sleep(interval)
        return last


def markdown_to_plain_text(md: str) -> str:
    """把企微 markdown 摘要转成 Admin text 纯文本。"""
    import re
    text = md
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"<font[^>]*>(.*?)</font>", r"\1", text)
    text = re.sub(r"^>\s*", "", text, flags=re.M)
    text = re.sub(r"^---\s*$", "", text, flags=re.M)
    lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    return "\n".join(lines)


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[:limit].rstrip("，。！？；,.;!?") + "…"


def _format_cn_date(date_str: str) -> str:
    try:
        from datetime import datetime as _dt
        d = _dt.strptime(date_str.strip(), "%Y-%m-%d")
        return f"{d.year}年{d.month}月{d.day}日"
    except (ValueError, AttributeError):
        return date_str


def build_daily_text_payload(
    featured_items: list[dict],
    tech_items: list[dict],
    *,
    date_str: str,
    daily_url: str = "",
    featured_limit: int = 8,
    tech_limit: int = 4,
) -> str:
    """构建 Admin text 正文：精选 8 + 科技 4。

    排版约定（运小星纯文本）：
    - 抬头 + 日期
    - 一句开场
    - 🔥 今日精选 / 🤖 科技动态 分区
    - 引导点下方带图卡片进日报（正文不再堆长链接）
    """
    cn_date = _format_cn_date(date_str)
    feat = featured_items[:featured_limit]
    tech = tech_items[:tech_limit]

    lines: list[str] = [
        f"📰 晨间星闻 · {cn_date}",
        "",
        "各位同事早上好！今日跨境物流与科技要点如下——",
        "",
        "🔥 今日精选",
    ]
    if feat:
        for i, it in enumerate(feat, 1):
            lines.append(f"{i}. {_clip(it.get('title') or '', 48)}")
    else:
        lines.append("（暂无）")

    lines.extend(["", "🤖 科技动态"])
    if tech:
        for i, it in enumerate(tech, 1):
            lines.append(f"{i}. {_clip(it.get('title') or '', 48)}")
    else:
        lines.append("（暂无）")

    lines.extend([
        "",
        "👇 点击下方卡片，查看完整日报与更多解读",
    ])
    if daily_url:
        tracked = with_utm(daily_url, source="wecom", medium="admin", campaign=date_str, content="text")
        lines.append(f"（也可直接打开：{tracked}）")
    return "\n".join(lines)


def build_daily_card_payload(
    *,
    title: str = "",
    desc: str = "",
    daily_url: str,
    banner_url: str,
    date_str: str = "",
    featured_count: int = 0,
    tech_count: int = 0,
) -> dict:
    """构建带封面图的 template_card。

    必须用 news_notice（图文封面），不能用 text_notice（纯文字，card_image 不展示）。
    与 7/29 手推成功结构对齐：card_image + card_action + jump_list。
    """
    if not banner_url:
        raise AdminError("卡片必须带封面图：banner_url 为空，请先 upload_media")
    if not daily_url:
        raise AdminError("卡片链接 daily_url 不能为空")

    cn_date = _format_cn_date(date_str) if date_str else ""
    # 与历史成功推送一致：短标题「M月D日 · 今日速览」
    if not title:
        if date_str:
            try:
                from datetime import datetime as _dt
                d = _dt.strptime(date_str.strip(), "%Y-%m-%d")
                title = f"{d.month}月{d.day}日 · 今日速览"
            except (ValueError, AttributeError):
                title = f"{cn_date} · 今日速览" if cn_date else "今日速览"
        else:
            title = "今日速览"
    if not desc:
        parts = []
        if featured_count:
            parts.append(f"精选{featured_count}条")
        if tech_count:
            parts.append(f"科技{tech_count}条")
        desc = "点此阅读完整内容" if not parts else f"{' · '.join(parts)} · 点此阅读完整内容"

    card_url = with_utm(daily_url, source="wecom", medium="admin", campaign=date_str, content="card")
    return {
        "card_type": "news_notice",
        "source": {"desc": "晨间星闻"},
        "main_title": {"title": title, "desc": desc},
        "card_image": {"url": banner_url, "aspect_ratio": 2.25},
        "card_action": {"type": 1, "url": card_url},
        "jump_list": [
            {"type": 1, "title": "阅读完整日报", "url": card_url},
        ],
    }
