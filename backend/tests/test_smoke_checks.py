"""每日巡检 smoke_checks 与企微推送的单测。"""
import os
import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import smoke_checks  # noqa: E402
from notifiers import wecom  # noqa: E402


def _ok_health():
    return {"status": "ok", "llm_configured": True, "logistics": {"healthy": True}}


def _logistics_with(counts, *, extras=None):
    """按 task 造条目；extras 可注入完整 item 覆盖（用于政策关键词归类）。"""
    items = []
    for task, n in counts.items():
        for i in range(n):
            items.append({
                "task_type": task,
                "title": f"{task}-{i}",
                "summary": "普通摘要无政策关键词",
                "source_url": f"https://e.com/{task}/{i}",
            })
    if extras:
        items.extend(extras)
    return {"date": "2026-07-20", "total": len(items), "items": items, "error": None}


class SmokeChecksTest(unittest.TestCase):
    def test_section_counts_align_with_daily_exclude_wiki_from_industry(self):
        """百科单独计入 wiki；行业动态不含百科。"""
        r = smoke_checks.run_smoke_checks(
            health=_ok_health(),
            briefing={"total": 48},
            logistics=_logistics_with({
                "logistics-daily": 9, "crossborder-platform": 22,
                "shipping-port": 29, "by56-wiki": 17,
                "policy-official": 3, "global-news": 0,
            }, extras=[{
                "task_type": "global-news",
                "title": "红海地缘冲突升级影响航运",
                "summary": "制裁与海峡封锁导致运价上涨。",
                "source_url": "https://e.com/g1",
            }]),
            featured={"finalized": True, "source": "auto", "items": [
                {"title": "安特卫普港罢工", "source_url": "https://www.ship.sh/articles/x"},
                {"title": "美 CPSC 新政", "source_url": "https://mjzj.com/a"},
                {"title": "锂电池出口新规", "source_url": "https://5688.cn/b"},
            ]},
            daily_html="<title>晨间星闻</title>",
        )
        self.assertEqual(r.status, "ok")
        self.assertEqual(r.alerts, [])
        self.assertEqual(r.industry_total, 60)  # 9+22+29，不含百科
        self.assertEqual(r.wiki_total, 17)
        self.assertEqual(r.policy_total, 4)  # 3 official + 1 geo with policy keywords
        self.assertEqual(r.ai_total, 48)

    def test_classify_wiki_and_policy_official(self):
        self.assertEqual(
            smoke_checks.classify_ops_section({"task_type": "by56-wiki", "title": "百科"}),
            "wiki",
        )
        self.assertEqual(
            smoke_checks.classify_ops_section({
                "task_type": "policy-official",
                "title": "海关公告",
                "summary": "无关词",
            }),
            "policy",
        )
        self.assertEqual(
            smoke_checks.classify_ops_section({
                "task_type": "global-news",
                "title": "普通航运新闻",
                "summary": "某港口货量上升",
            }),
            "industry",  # 无政策关键词时不进政策栏（与 daily 一致）
        )

    def test_warns_on_zero_modules_and_low_totals(self):
        r = smoke_checks.run_smoke_checks(
            health=_ok_health(),
            briefing={"total": 0},
            logistics=_logistics_with({
                "logistics-daily": 0, "crossborder-platform": 0,
                "shipping-port": 0, "by56-wiki": 0,
                "policy-official": 0, "global-news": 0,
            }),
            featured={"finalized": False, "needs_auto_format": True, "items": []},
            daily_html="<title>晨间星闻</title>",
        )
        self.assertEqual(r.status, "warn")
        msgs = " ".join(a["msg"] for a in r.alerts)
        self.assertIn("物流", msgs)
        self.assertIn("百科", msgs)
        self.assertIn("行业动态", msgs)
        self.assertIn("政策动态", msgs)
        self.assertIn("科技动态", msgs)
        self.assertIn("尚未定稿", msgs)

    def test_error_on_bad_health(self):
        r = smoke_checks.run_smoke_checks(
            health={"status": "broken"},
            briefing={},
            logistics={},
            featured={},
        )
        self.assertEqual(r.status, "error")
        self.assertTrue(any("health" in a["msg"] for a in r.alerts))

    def test_featured_ad_suspect_flagged(self):
        r = smoke_checks.run_smoke_checks(
            health=_ok_health(),
            briefing={"total": 10},
            logistics=_logistics_with({"logistics-daily": 5, "shipping-port": 5}),
            featured={"finalized": True, "source": "auto", "items": [
                {"title": "咔咕网推一站式跨境物流服务", "source_url": "https://www.ourcargo.com/about.html"},
                {"title": "某公司高薪诚聘报关员", "source_url": "https://e.com/jobs"},
            ]},
            daily_html="晨间星闻",
        )
        self.assertIn("warn", {a["level"] for a in r.alerts})
        self.assertTrue(any("疑似广告" in a["msg"] for a in r.alerts))


class WecomNotifierTest(unittest.TestCase):
    def test_build_markdown_aligns_sections_and_omits_timing_footer(self):
        r = smoke_checks.run_smoke_checks(
            health=_ok_health(),
            briefing={"total": 48},
            logistics=_logistics_with({
                "logistics-daily": 9, "crossborder-platform": 22,
                "shipping-port": 29, "by56-wiki": 17,
                "policy-official": 3, "global-news": 0,
            }),
            featured={"finalized": True, "source": "auto", "items": [
                {"title": "安特卫普港罢工致停摆", "source_url": "https://www.ship.sh/articles/x"},
            ]},
            daily_html="晨间星闻",
        )
        md = wecom.build_markdown_report(r, date_str="2026-07-20", env="prod", elapsed_sec=1.23)
        self.assertIn("晨间星闻日报 2026-07-20", md)
        self.assertIn("行业动态: 60", md)
        self.assertIn("百运百科: 17", md)
        self.assertIn("科技动态: 48", md)
        self.assertIn("行业源: 物流9", md)
        self.assertNotIn("百科11", md)  # 百科不再塞进行业合计行
        self.assertNotIn("耗时", md)
        self.assertNotIn("只读巡检", md)
        self.assertNotIn("不触发抓取", md)

    def test_build_markdown_shows_alerts(self):
        r = smoke_checks.run_smoke_checks(
            health={"status": "degraded", "llm_configured": False},
            briefing={"total": 0},
            logistics={"items": [], "error": "暂无数据"},
            featured={"finalized": False, "items": []},
            daily_html="",
        )
        md = wecom.build_markdown_report(r, date_str="2026-07-20")
        self.assertIn("⚠️", md)
        self.assertIn("告警", md)

    # ── 每日内容推送：摘要 markdown + 图文卡片 news ──

    def test_build_daily_push_markdown_lists_featured_and_tech(self):
        featured = [
            {"title": f"精选标题{i}", "source": "auto", "finalized": True,
             "what_happened": f"事件{i}", "image": f"https://img/{i}.jpg"}
            for i in range(8)
        ]
        tech = [{"title": f"科技标题{i}", "summary": f"摘要{i}"} for i in range(10)]
        md = wecom.build_daily_push_markdown(featured, tech, date_str="2026-07-22", daily_url="https://x/daily")
        self.assertIn("2026年7月22日", md)
        self.assertIn("🔥 今日精选", md)
        self.assertNotIn("已定稿", md)
        self.assertNotIn("· auto ·", md)
        self.assertIn("**8.** 精选标题7", md)
        self.assertNotIn("精选标题8", md)
        self.assertNotIn('color="comment"', md)
        self.assertNotIn("共10条", md)
        self.assertNotIn("精选4条", md)
        self.assertIn("🤖 科技动态", md)
        self.assertIn("**4.** 科技标题3", md)
        self.assertNotIn("科技标题4", md)
        self.assertIn("https://x/daily", md)

    def test_build_daily_push_markdown_handles_empty(self):
        md = wecom.build_daily_push_markdown([], [], date_str="2026-07-22")
        self.assertIn("2026年7月22日", md)
        self.assertIn("精选", md)
        self.assertIn("（暂无）", md)

    def test_build_daily_push_news_articles_batches_to_8(self):
        featured = [
            {"title": f"精选{i}", "what_happened": f"事件{i}", "image": f"https://img/f{i}.jpg",
             "source_url": f"https://src/f{i}"}
            for i in range(8)
        ]
        tech = [
            {"title": f"科技{i}", "summary": f"摘要{i}", "image": f"https://img/t{i}.jpg",
             "url": f"https://src/t{i}"}
            for i in range(4)
        ]
        batches = wecom.build_daily_push_news_articles(featured, tech, daily_url="https://x/daily")
        # 12 张卡片 → 2 批（8 + 4）
        self.assertEqual(len(batches), 2)
        self.assertEqual(len(batches[0]), 8)
        self.assertEqual(len(batches[1]), 4)
        # 每张卡片字段完整
        card = batches[0][0]
        self.assertEqual(card["title"], "精选0")
        self.assertEqual(card["url"], "https://x/daily")
        self.assertEqual(card["picurl"], "https://img/f0.jpg")
        self.assertIn("事件0", card["description"])

    def test_build_daily_push_news_articles_fallback_to_source_url(self):
        """daily_url 为空时，卡片 url 回退到原文链接。"""
        featured = [{"title": "精选1", "what_happened": "事件", "source_url": "https://src/1"}]
        tech = [{"title": "科技1", "summary": "摘要", "url": "https://src/2"}]
        batches = wecom.build_daily_push_news_articles(featured, tech, daily_url="")
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0][0]["url"], "https://src/1")
        self.assertEqual(batches[0][1]["url"], "https://src/2")

    def test_build_daily_push_news_articles_skips_items_without_url(self):
        """daily_url 为空且条目无链接时跳过该卡片。"""
        featured = [{"title": "无链接精选", "what_happened": "事件"}]
        tech = [{"title": "有链接科技", "summary": "摘要", "url": "https://src/1"}]
        batches = wecom.build_daily_push_news_articles(featured, tech, daily_url="")
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 1)
        self.assertEqual(batches[0][0]["title"], "有链接科技")

    def test_build_daily_push_news_articles_caps_to_8_plus_4(self):
        featured = [{"title": f"F{i}", "what_happened": "x"} for i in range(12)]
        tech = [{"title": f"T{i}", "summary": "y"} for i in range(12)]
        batches = wecom.build_daily_push_news_articles(featured, tech, daily_url="https://x/daily")
        total = sum(len(b) for b in batches)
        self.assertEqual(total, 12)
        titles = [c["title"] for b in batches for c in b]
        self.assertEqual(titles[:8], [f"F{i}" for i in range(8)])
        self.assertEqual(titles[8:], [f"T{i}" for i in range(4)])

    def test_build_daily_push_news_articles_strips_empty_picurl(self):
        featured = [{"title": "无图精选", "what_happened": "事件"}]
        batches = wecom.build_daily_push_news_articles(featured, [], daily_url="https://x/daily")
        self.assertEqual(len(batches), 1)
        self.assertEqual(batches[0][0]["picurl"], "")

    def test_send_daily_push_sends_markdown_then_news(self):
        calls = []

        def fake_send_wecom(webhook, md, *, timeout=10):
            calls.append(("markdown", md))
            return {"errcode": 0}

        def fake_send_news(webhook, articles, *, timeout=10):
            calls.append(("news", articles))
            return {"errcode": 0}

        featured = [{"title": "精选1", "what_happened": "事件1", "source": "auto", "finalized": True}]
        tech = [{"title": "科技1", "summary": "摘要1"}]
        import unittest.mock as mock
        with mock.patch.object(wecom, "send_wecom", fake_send_wecom), \
             mock.patch.object(wecom, "send_wecom_news", fake_send_news):
            # send_news=True → 先 markdown 后 news
            result = wecom.send_daily_push(
                "https://qyapi/x", featured, tech,
                date_str="2026-07-22", daily_url="https://x/daily",
                send_news=True,
            )
        self.assertTrue(result["markdown"])
        self.assertEqual(len(result["news"]), 1)
        self.assertTrue(result["news"][0])
        self.assertEqual(result["errors"], [])
        self.assertEqual(calls[0][0], "markdown")
        self.assertEqual(calls[1][0], "news")
        self.assertIn("精选1", calls[0][1])

    def test_send_daily_push_default_skips_news(self):
        """默认 send_news=False，只推 markdown 不推 news。"""
        calls = []

        def fake_send_wecom(webhook, md, *, timeout=10):
            calls.append(("markdown", md))
            return {"errcode": 0}

        def fake_send_news(webhook, articles, *, timeout=10):
            calls.append(("news", articles))
            return {"errcode": 0}

        featured = [{"title": "精选1", "what_happened": "事件1", "source": "auto", "finalized": True}]
        tech = [{"title": "科技1", "summary": "摘要1"}]
        import unittest.mock as mock
        with mock.patch.object(wecom, "send_wecom", fake_send_wecom), \
             mock.patch.object(wecom, "send_wecom_news", fake_send_news):
            result = wecom.send_daily_push(
                "https://qyapi/x", featured, tech,
                date_str="2026-07-22", daily_url="https://x/daily",
            )
        self.assertTrue(result["markdown"])
        self.assertEqual(result["news"], [])  # 不推 news
        self.assertEqual(len(calls), 1)  # 只有 markdown
        self.assertEqual(calls[0][0], "markdown")

    def test_build_daily_push_markdown_never_shows_finalized_label(self):
        """推送文案不展示「已定稿 / auto / N条」元信息。"""
        empty = wecom.build_daily_push_markdown([], [{"title": "科技1", "summary": "摘要"}], date_str="2026-07-22")
        self.assertNotIn("已定稿", empty)
        self.assertIn("今日精选", empty)

        unfinalized = wecom.build_daily_push_markdown(
            [{"title": "占位", "finalized": False, "source": "rules"}], [], date_str="2026-07-22"
        )
        self.assertNotIn("已定稿", unfinalized)

        finalized = wecom.build_daily_push_markdown(
            [{"title": "正式稿", "finalized": True, "source": "auto"}], [], date_str="2026-07-22"
        )
        self.assertNotIn("已定稿", finalized)
        self.assertNotIn("· auto ·", finalized)


class DailyContentPushTest(unittest.TestCase):
    """run_daily_content_push 的 finalized 门禁测试。"""

    def setUp(self):
        sys.path.insert(0, str(SCRIPTS_DIR))

    def test_skips_push_when_featured_not_finalized(self):
        """精选未定稿时跳过推送，pushed=False。"""
        from unittest.mock import patch
        import daily_smoke

        def fake_get(url, **kw):
            if "featured" in url:
                return {"items": [{"title": "占位"}], "finalized": False}
            if "briefing" in url and "logistics" not in url:
                return {"items": [{"title": "科技1"}]}
            return {}

        with patch.object(daily_smoke, "_http_get_json", side_effect=fake_get), \
             patch.object(daily_smoke, "send_daily_push") as send:
            summary = daily_smoke.run_daily_content_push(push=True)
        self.assertFalse(summary["pushed"])
        self.assertIn("未定稿", summary["error"])
        send.assert_not_called()  # 不应调用推送

    def test_pushes_when_featured_finalized(self):
        """精选已定稿时正常推送。"""
        from unittest.mock import patch
        import daily_smoke

        def fake_get(url, **kw):
            if "push-top" in url:
                return {"items": [{"title": f"Top{i}", "finalized": True} for i in range(8)], "finalized": True}
            if "featured" in url:
                return {"items": [{"title": "正式", "finalized": True}], "finalized": True}
            if "briefing" in url and "logistics" not in url:
                return {"items": [{"title": "科技1"}]}
            return {}

        send_result = {"markdown": True, "news": [], "errors": []}
        with patch.dict(os.environ, {"WECOM_WEBHOOK_URL": "https://hook/x"}, clear=False), \
             patch.object(daily_smoke, "_http_get_json", side_effect=fake_get), \
             patch.object(daily_smoke, "send_daily_push", return_value=send_result) as send:
            summary = daily_smoke.run_daily_content_push(push=True)
        self.assertTrue(summary["pushed"])
        send.assert_called_once()

    def test_prefers_daily_webhook_over_default(self):
        """配置了 WECOM_WEBHOOK_URL_DAILY 时优先用它，而非 WECOM_WEBHOOK_URL。"""
        from unittest.mock import patch
        import daily_smoke

        def fake_get(url, **kw):
            if "push-top" in url:
                return {"items": [{"title": f"Top{i}", "finalized": True} for i in range(8)], "finalized": True}
            if "featured" in url:
                return {"items": [{"title": "正式", "finalized": True}], "finalized": True}
            if "briefing" in url and "logistics" not in url:
                return {"items": [{"title": "科技1"}]}
            return {}

        send_result = {"markdown": True, "news": [], "errors": []}
        env = {
            "WECOM_WEBHOOK_URL": "https://hook/default",
            "WECOM_WEBHOOK_URL_DAILY": "https://hook/daily",
        }
        with patch.dict(os.environ, env, clear=False), \
             patch.object(daily_smoke, "_http_get_json", side_effect=fake_get), \
             patch.object(daily_smoke, "send_daily_push", return_value=send_result) as send:
            daily_smoke.run_daily_content_push(push=True)
        # 应该用 daily webhook
        args, kwargs = send.call_args
        self.assertEqual(args[0], "https://hook/daily")

    def test_falls_back_to_default_webhook(self):
        """没配 WECOM_WEBHOOK_URL_DAILY 时回退到 WECOM_WEBHOOK_URL。"""
        from unittest.mock import patch
        import daily_smoke

        def fake_get(url, **kw):
            if "push-top" in url:
                return {"items": [{"title": f"Top{i}", "finalized": True} for i in range(8)], "finalized": True}
            if "featured" in url:
                return {"items": [{"title": "正式", "finalized": True}], "finalized": True}
            if "briefing" in url and "logistics" not in url:
                return {"items": [{"title": "科技1"}]}
            return {}

        send_result = {"markdown": True, "news": [], "errors": []}
        env = {"WECOM_WEBHOOK_URL": "https://hook/default"}
        # 确保没配 DAILY 变量
        env.pop("WECOM_WEBHOOK_URL_DAILY", None)
        with patch.dict(os.environ, env, clear=False), \
             patch.object(daily_smoke, "_http_get_json", side_effect=fake_get), \
             patch.object(daily_smoke, "send_daily_push", return_value=send_result) as send:
            daily_smoke.run_daily_content_push(push=True)
        args, kwargs = send.call_args
        self.assertEqual(args[0], "https://hook/default")


if __name__ == "__main__":
    unittest.main()
