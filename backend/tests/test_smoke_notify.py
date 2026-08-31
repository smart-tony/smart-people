"""事件触发企微巡检调度单测。"""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import smoke_notify  # noqa: E402


class SmokeNotifyTest(unittest.TestCase):
    def setUp(self):
        smoke_notify._last_notify_at.clear()

    def test_disabled_without_webhook(self):
        with patch.dict(os.environ, {"WECOM_WEBHOOK_URL": "", "SMOKE_NOTIFY_ON_EVENT": "true"}, clear=False):
            self.assertFalse(smoke_notify._enabled())

    def test_disabled_by_flag(self):
        with patch.dict(
            os.environ,
            {"WECOM_WEBHOOK_URL": "https://example.com/hook", "SMOKE_NOTIFY_ON_EVENT": "false"},
            clear=False,
        ):
            self.assertFalse(smoke_notify._enabled())

    def test_cooldown_skips_same_key(self):
        calls = []

        with patch.dict(
            os.environ,
            {
                "WECOM_WEBHOOK_URL": "https://example.com/hook",
                "SMOKE_NOTIFY_ON_EVENT": "true",
                "SMOKE_NOTIFIER": "wecom",
                "SMOKE_NOTIFY_COOLDOWN_SECONDS": "60",
                "PORT": "8000",
            },
            clear=False,
        ):
            with patch("threading.Thread") as th:
                smoke_notify.schedule_smoke_notify("精选更新（auto）")
                smoke_notify.schedule_smoke_notify("精选更新（manual）")
                self.assertEqual(th.call_count, 1)

            with patch("threading.Thread") as th2:
                with patch.dict(os.environ, {"SMOKE_DAILY_PUSH": "true"}, clear=False):
                    smoke_notify.schedule_smoke_daily_push()
                    smoke_notify.schedule_smoke_daily_push()
                self.assertEqual(th2.call_count, 1)

    def test_reason_key(self):
        self.assertEqual(smoke_notify._reason_key("定时早报（08:30）"), "scheduled_daily")
        self.assertEqual(smoke_notify._reason_key("精选更新（manual）"), "featured")

    def test_daily_disabled_returns_false(self):
        with patch.dict(
            os.environ,
            {"WECOM_WEBHOOK_URL": "https://example.com/hook", "SMOKE_DAILY_PUSH": "false"},
            clear=False,
        ):
            self.assertFalse(smoke_notify.schedule_smoke_daily_push())

    def test_markdown_includes_reason(self):
        sys.path.insert(0, str(BACKEND.parent / "scripts"))
        from notifiers import wecom
        import smoke_checks

        r = smoke_checks.run_smoke_checks(
            health={"status": "ok", "llm_configured": True},
            briefing={"total": 1},
            logistics={"items": [{"task_type": "logistics-daily", "title": "t", "summary": "s"}]},
            featured={"finalized": True, "source": "auto", "items": [{"title": "a"}]},
            daily_html="晨间星闻",
        )
        md = wecom.build_markdown_report(
            r, date_str="2026-07-20", reason="抓取完成（scheduled）"
        )
        self.assertIn("触发：抓取完成（scheduled）", md)


if __name__ == "__main__":
    unittest.main()
