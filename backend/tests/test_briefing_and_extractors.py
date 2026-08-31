import sys
import unittest
import os
import time
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _test_bootstrap  # noqa: F401,E402  重定向 weeks.db/hot.db 到临时库


class BriefingShapeTest(unittest.TestCase):
    def test_normalize_logistics_payload_supports_page_fields(self):
        from routes.briefing import _normalize_logistics_payload

        payload = _normalize_logistics_payload(
            {
                "sources": [{"label": "物流资讯", "task_type": "logistics-daily", "count": 1}],
                "items": [
                    {
                        "title": "  1秒前 TikTok升级AI营销工具 分享至  ",
                        "source_name": "出海网快讯",
                        "source_url": "https://www.chwang.com/news/123",
                        "ai_summary": "平台升级 AI 营销工具，可能影响跨境商家的投放效率、订单转化和履约节奏，需要关注后续规则变化。",
                    }
                ],
            },
            default_task="logistics-daily",
            default_label="物流资讯",
        )

        item = payload["items"][0]
        self.assertEqual(item["task"], "logistics-daily")
        self.assertEqual(item["label"], "物流资讯")
        self.assertEqual(item["summary"], "平台升级 AI 营销工具，可能影响跨境商家的投放效率、订单转化和履约节奏，需要关注后续规则变化。")
        self.assertEqual(item["ai_summary"], "平台升级 AI 营销工具，可能影响跨境商家的投放效率、订单转化和履约节奏，需要关注后续规则变化。")
        self.assertEqual(item["title"], "TikTok升级AI营销工具")
        self.assertIn("updated_at", payload)

    def test_local_date_bounds_cover_shanghai_morning_scrape(self):
        from datetime import datetime, timezone
        from zoneinfo import ZoneInfo
        from settings import local_date_bounds

        sh = ZoneInfo("Asia/Shanghai")
        # 上海 2026-07-10 06:30 = UTC 2026-07-09 22:30，应归入上海「7月10日」
        sample = datetime(2026, 7, 9, 22, 30, 0, tzinfo=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        start, end = local_date_bounds("2026-07-10")
        self.assertLessEqual(start, sample)
        self.assertLess(sample, end)

        # 上海 2026-07-10 07:59 仍在同一天
        sample2 = datetime(2026, 7, 9, 23, 59, 0, tzinfo=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.assertLess(sample2, end)

        # 上海 2026-07-10 08:00 = UTC 2026-07-10 00:00
        day_start_utc = datetime(2026, 7, 10, 0, 0, 0, tzinfo=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        self.assertLessEqual(start, day_start_utc)
        self.assertLess(day_start_utc, end)

    def test_beijing_refresh_schedule_slots(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from settings import allow_page_stale_refresh, next_scheduled_refresh

        sh = ZoneInfo("Asia/Shanghai")
        before = datetime(2026, 7, 13, 8, 0, tzinfo=sh)
        self.assertEqual(next_scheduled_refresh(before).strftime("%H:%M"), "08:30")
        mid = datetime(2026, 7, 13, 9, 0, tzinfo=sh)
        self.assertEqual(next_scheduled_refresh(mid).strftime("%H:%M"), "10:00")
        after_noon = datetime(2026, 7, 13, 12, 0, tzinfo=sh)
        self.assertEqual(next_scheduled_refresh(after_noon).strftime("%H:%M"), "14:00")
        evening = datetime(2026, 7, 13, 18, 0, tzinfo=sh)
        nxt = next_scheduled_refresh(evening)
        self.assertEqual(nxt.strftime("%Y-%m-%d %H:%M"), "2026-07-14 08:30")
        self.assertFalse(allow_page_stale_refresh(evening))
        self.assertTrue(allow_page_stale_refresh(datetime(2026, 7, 13, 10, 30, tzinfo=sh)))
        self.assertFalse(allow_page_stale_refresh(datetime(2026, 7, 13, 8, 29, tzinfo=sh)))
        self.assertTrue(allow_page_stale_refresh(datetime(2026, 7, 13, 15, 0, tzinfo=sh)))
        self.assertFalse(allow_page_stale_refresh(datetime(2026, 7, 13, 15, 1, tzinfo=sh)))

    def test_resolve_query_date_rejects_invalid(self):
        from settings import resolve_query_date

        self.assertEqual(resolve_query_date("2026-07-13"), "2026-07-13")
        self.assertEqual(resolve_query_date(" 2026-07-13 "), "2026-07-13")
        self.assertEqual(resolve_query_date("2026-13-40", default="2099-01-01"), "2099-01-01")
        self.assertEqual(resolve_query_date("not-a-date", default="2099-01-01"), "2099-01-01")
        self.assertEqual(resolve_query_date("", default="2099-01-01"), "2099-01-01")

    def test_featured_auto_format_only_after_scheduled_or_admin_scrape(self):
        from routes.briefing import _should_auto_format_featured_after_refresh

        self.assertTrue(
            _should_auto_format_featured_after_refresh("auto_refresh_schedule:10:00")
        )
        self.assertTrue(
            _should_auto_format_featured_after_refresh("auto_refresh_schedule:08:30")
        )
        self.assertTrue(_should_auto_format_featured_after_refresh("admin_scrape_all"))
        self.assertFalse(_should_auto_format_featured_after_refresh("stale_page_load"))
        self.assertFalse(_should_auto_format_featured_after_refresh("logistics_page_load"))
        self.assertFalse(_should_auto_format_featured_after_refresh("featured_page_load"))
        self.assertFalse(_should_auto_format_featured_after_refresh("live_refresh"))
        self.assertFalse(_should_auto_format_featured_after_refresh(""))

    def test_daily_smoke_catch_up_grace_window(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from settings import should_catch_up_daily_smoke_push

        sh = ZoneInfo("Asia/Shanghai")
        # 08:35 仍在默认 15 分钟宽限内 → 补推
        self.assertTrue(
            should_catch_up_daily_smoke_push(
                datetime(2026, 7, 21, 8, 35, tzinfo=sh), last_pushed_day=""
            )
        )
        # 今日已推过 → 不补
        self.assertFalse(
            should_catch_up_daily_smoke_push(
                datetime(2026, 7, 21, 8, 35, tzinfo=sh), last_pushed_day="2026-07-21"
            )
        )
        # 10:00 超出宽限 → 不补（等明天）
        self.assertFalse(
            should_catch_up_daily_smoke_push(
                datetime(2026, 7, 21, 10, 0, tzinfo=sh), last_pushed_day=""
            )
        )
        # 08:29 尚未到点 → 不补
        self.assertFalse(
            should_catch_up_daily_smoke_push(
                datetime(2026, 7, 21, 8, 29, tzinfo=sh), last_pushed_day=""
            )
        )

    def test_auto_refresh_loop_source_has_no_undefined_names(self):
        import ast
        from pathlib import Path

        src = Path(__file__).resolve().parents[1] / "server.py"
        tree = ast.parse(src.read_text(encoding="utf-8"))
        # 确保循环体内不再引用未导入的 next_scheduled_refresh
        loop_fn = next(
            n for n in tree.body
            if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)) and n.name == "_auto_refresh_loop"
        )
        names = {node.id for node in ast.walk(loop_fn) if isinstance(node, ast.Name)}
        self.assertNotIn("next_scheduled_refresh", names)
        self.assertIn("seconds_until_next_refresh", names)


    def test_parse_amz123_kx_list_payload(self):
        from routes.scrape import _parse_amz123_kx_list_payload

        payload = {
            "status": 0,
            "data": {
                "row_map": {
                    "1784563200": {
                        "kx_content": [
                            {
                                "id": "abc123",
                                "title": "欧盟对速卖通处以巨额罚款 指其未有效履行数字服务法义务",
                                "description": "AMZ123获悉，欧盟委员会宣布对中国电商平台速卖通处以罚款。",
                                "url": "",
                            }
                        ]
                    },
                    "1784476800": {
                        "kx_content": [
                            {
                                "id": "def456",
                                "title": "短",
                                "description": "太短标题应被过滤",
                            },
                            {
                                "id": "ghi789",
                                "title": "亚马逊调整 FBA 入仓规则影响跨境卖家出货节奏",
                                "description": "AMZ123获悉，亚马逊近日公布入仓规则调整。",
                                "url": "https://www.amz123.com/kx/ghi789",
                            },
                        ]
                    },
                }
            },
        }
        articles = _parse_amz123_kx_list_payload(payload, limit=10)
        self.assertEqual(len(articles), 2)
        self.assertEqual(articles[0].title.startswith("欧盟"), True)
        self.assertEqual(articles[0].url, "https://www.amz123.com/kx/abc123")
        self.assertIn("速卖通", articles[0].content_snippet or "")
        # 发布日期必须被盖戳，filter_recent_articles 才能正确按天过滤
        self.assertIn("[发布日期:", articles[0].content_snippet or "")
        self.assertEqual(articles[1].url, "https://www.amz123.com/kx/ghi789")
        self.assertIn("[发布日期:", articles[1].content_snippet or "")

    def test_parse_amz123_kx_uses_item_published_at_when_present(self):
        from routes.scrape import _parse_amz123_kx_list_payload

        # 条目级 published_at 优先于日界 unix
        payload = {
            "status": 0,
            "data": {
                "row_map": {
                    "1784563200": {
                        "kx_content": [
                            {
                                "id": "x1",
                                "title": "测试条目级发布日期是否优先于日界",
                                "description": "正文",
                                "published_at": 1784000000,
                            }
                        ]
                    },
                }
            },
        }
        articles = _parse_amz123_kx_list_payload(payload, limit=5)
        self.assertEqual(len(articles), 1)
        from datetime import datetime
        expected = datetime.fromtimestamp(1784000000).strftime("%Y-%m-%d")
        self.assertIn(f"[发布日期: {expected}]", articles[0].content_snippet or "")

    def test_amz123_kx_sources_wired_in_config(self):
        from routes.scrape import pick_sources

        policy = {s["id"]: s for s in pick_sources("policy-official", [])}
        platform = {s["id"]: s for s in pick_sources("crossborder-platform", [])}
        self.assertIn("amz123_kx_policy", policy)
        self.assertEqual(policy["amz123_kx_policy"].get("category_id"), 6)
        self.assertEqual(policy["amz123_kx_policy"].get("extractor"), "amz123_kx")
        self.assertIn("amz123_kx_platform", platform)
        self.assertEqual(platform["amz123_kx_platform"].get("category_id"), 8)
        self.assertNotIn("amz123", platform)  # 旧源已 enabled:false


class ExtractorNoiseTest(unittest.TestCase):
    def test_extract_publish_date_prefers_raw_html_date_nodes(self):
        from routes.scrape import _extract_publish_date

        html = """
        <html>
          <head>
            <meta property="og:image" content="https://res.by56.com/upload/News/2026/7/image.png">
          </head>
          <body>
            <div class="detail-date"><span>2026年07月09日 17:13:33 更新</span></div>
            <article>正文里没有标准发布时间。</article>
          </body>
        </html>
        """

        self.assertEqual(_extract_publish_date(html), "2026-07-09")

    def test_long_body_compact_trigger_uses_body_without_publish_date(self):
        from models import RawArticle
        from routes.scrape import _should_compact_long_body_with_llm

        old_enabled = os.environ.get("COMPACT_LONG_BODY_WITH_LLM")
        old_min_chars = os.environ.get("COMPACT_LONG_BODY_MIN_CHARS")
        try:
            os.environ["COMPACT_LONG_BODY_WITH_LLM"] = "true"
            os.environ["COMPACT_LONG_BODY_MIN_CHARS"] = "800"
            long_article = RawArticle(
                title="长正文测试",
                url="https://example.com/a",
                content_snippet="[发布日期: 2026-07-09]\n\n" + "这是一段正文。" * 120,
            )
            short_article = RawArticle(
                title="短正文测试",
                url="https://example.com/b",
                content_snippet="[发布日期: 2026-07-09]\n\n短正文。",
            )

            self.assertTrue(_should_compact_long_body_with_llm(long_article, "logistics-daily"))
            self.assertFalse(_should_compact_long_body_with_llm(short_article, "logistics-daily"))
        finally:
            if old_enabled is None:
                os.environ.pop("COMPACT_LONG_BODY_WITH_LLM", None)
            else:
                os.environ["COMPACT_LONG_BODY_WITH_LLM"] = old_enabled
            if old_min_chars is None:
                os.environ.pop("COMPACT_LONG_BODY_MIN_CHARS", None)
            else:
                os.environ["COMPACT_LONG_BODY_MIN_CHARS"] = old_min_chars

    def test_compact_runs_in_parallel_respects_max_items_and_concurrency(self):
        """并行精炼：受 MAX_ITEMS 截断、CONCURRENCY 限流、gather 并发执行。"""
        import asyncio
        from models import RawArticle
        from routes import scrape as scrape_mod

        saved = {k: os.environ.get(k) for k in (
            "COMPACT_LONG_BODY_MIN_CHARS", "COMPACT_LONG_BODY_MAX_ITEMS",
            "COMPACT_LONG_BODY_CONCURRENCY",
        )}
        os.environ["COMPACT_LONG_BODY_MIN_CHARS"] = "800"
        os.environ["COMPACT_LONG_BODY_MAX_ITEMS"] = "8"
        os.environ["COMPACT_LONG_BODY_CONCURRENCY"] = "3"
        articles = [
            RawArticle(
                title=f"长正文{i}",
                url=f"https://example.com/{i}",
                content_snippet="[发布日期: 2026-07-09]\n\n" + "这是一段正文。" * 120,
            )
            for i in range(12)
        ]

        calls = []
        active = 0
        max_active = 0

        def fake_compact(article, task_type):
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            calls.append(article.url)
            time.sleep(0.05)
            active -= 1
            return "精炼后正文" + article.url, 10

        orig = scrape_mod._compact_content_with_llm
        scrape_mod._compact_content_with_llm = fake_compact
        try:
            out, n, tokens = asyncio.run(
                scrape_mod.compact_long_article_contents_with_llm(articles, "logistics-daily")
            )
        finally:
            scrape_mod._compact_content_with_llm = orig
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

        self.assertEqual(n, 8)  # MAX_ITEMS=8 截断
        self.assertEqual(tokens, 80)
        self.assertEqual(len(calls), 8)
        self.assertLessEqual(max_active, 3)  # 并发不超过 CONCURRENCY
        self.assertGreater(max_active, 1)  # 确实并行了
        for a in out:
            if a.url in calls:
                self.assertEqual(a.content_snippet, "精炼后正文" + a.url)

    def test_compact_skips_when_max_items_zero(self):
        import asyncio
        from models import RawArticle
        from routes import scrape as scrape_mod

        saved = os.environ.get("COMPACT_LONG_BODY_MAX_ITEMS")
        os.environ["COMPACT_LONG_BODY_MAX_ITEMS"] = "0"
        articles = [
            RawArticle(title="x", url="https://example.com/1",
                       content_snippet="[发布日期: 2026-07-09]\n\n" + "正文。" * 120)
        ]
        out, n, tokens = asyncio.run(
            scrape_mod.compact_long_article_contents_with_llm(articles, "logistics-daily")
        )
        self.assertEqual(n, 0)
        self.assertEqual(tokens, 0)
        if saved is None:
            os.environ.pop("COMPACT_LONG_BODY_MAX_ITEMS", None)
        else:
            os.environ["COMPACT_LONG_BODY_MAX_ITEMS"] = saved
        from bs4 import BeautifulSoup
        from routes.scrape import _extract_articles_from_html

        wl123 = _extract_articles_from_html(
            {"id": "wl123_news", "name": "WL123", "url": "https://www.wl123.com/wu-liu-zi-xun"},
            """
            <a href="/company/fundpark">丰泊国际FundPark</a>
            <a href="/">WL123跨境物流导航生态资源服务平台 首页</a>
            <a href="/wu-liu-zi-xun/123.html">港口拥堵影响美线时效</a>
            """,
            "https://www.wl123.com/wu-liu-zi-xun",
            5,
        )
        self.assertEqual([a.title for a in wl123], ["港口拥堵影响美线时效"])

        cifnews = _extract_articles_from_html(
            {"id": "cifnews", "name": "雨果跨境", "url": "https://www.cifnews.com/"},
            """
            <a href="/product/2">亚马逊开店 一键开通18站点</a>
            <a href="/article/12345">美国FBA入仓预约规则更新</a>
            """,
            "https://www.cifnews.com/",
            5,
        )
        self.assertEqual([a.title for a in cifnews], ["美国FBA入仓预约规则更新"])

        ship = _extract_articles_from_html(
            {"id": "ship_sh", "name": "航运界", "url": "https://www.ship.sh/"},
            """
            <a href="mailto:editor@ship.sh">editor@ship.sh</a>
            <a href="/articles/red-sea">红海航线风险再次升温</a>
            """,
            "https://www.ship.sh/",
            5,
        )
        self.assertEqual([a.title for a in ship], ["红海航线风险再次升温"])

    def test_strip_5688_reading_meta_noise(self):
        from routes.scrape import strip_reading_meta, _clean_feed_title
        from routes.briefing import _clean_common_summary

        dirty = (
            "美西线现货合约配售价一周内重挫36.67%。市场... "
            "4 分钟阅读 · 2026-07-14 · 15 阅读 国际海运 海运运价 运价拐点初现 "
            "近日 SCFI 指数下跌，四大航线运价集体回落。"
        )
        cleaned = strip_reading_meta(dirty)
        self.assertNotIn("分钟阅读", cleaned)
        self.assertNotIn("15 阅读", cleaned)
        self.assertNotIn("国际海运", cleaned)
        self.assertIn("SCFI", cleaned)
        self.assertIn("近日", cleaned)

        via_summary = _clean_common_summary(dirty, "运价拐点初现")
        self.assertNotIn("分钟阅读", via_summary)
        self.assertNotIn("15 阅读", via_summary)
        self.assertIn("SCFI", via_summary)

        self.assertEqual(_clean_feed_title("海运新闻 运价拐点初现"), "运价拐点初现")
        self.assertEqual(_clean_feed_title("世界海关 CBP 清关新规"), "CBP 清关新规")

    def test_food_items_filtered_from_logistics_payload(self):
        from routes.briefing import _normalize_logistics_payload, _is_food_item

        self.assertTrue(_is_food_item(
            "欧盟首次对华农食产品启动反倾销调查",
            "北京鸭案影响中欧贸",
        ))

        payload = {
            "items": [
                {
                    "title": "欧盟首次对华农食产品启动反倾销调查",
                    "summary": "北京鸭案影响中欧贸易，涉农食产品反倾销。" + "x" * 40,
                    "source_url": "https://example.com/food",
                    "task": "global-news",
                },
                {
                    "title": "美西线运价一周重挫36%",
                    "summary": "SCFI 指数下跌，四大航线运价集体回落。" + "x" * 30,
                    "source_url": "https://example.com/freight",
                    "task": "shipping-port",
                },
            ]
        }
        out = _normalize_logistics_payload(payload)
        titles = [it["title"] for it in out.get("items", [])]
        self.assertIn("美西线运价一周重挫36%", titles)
        self.assertNotIn("欧盟首次对华农食产品启动反倾销调查", titles)

    def test_normalize_logistics_payload_dedupes_same_url_across_modules(self):
        from routes.briefing import _normalize_logistics_payload

        # AMZ123 政策/平台并行抓取可能命中同一 /kx/{id} URL
        payload = {
            "items": [
                {
                    "title": "亚马逊调整 FBA 入仓规则影响跨境卖家出货节奏",
                    "summary": "AMZ123获悉，亚马逊近日公布入仓规则调整。" + "x" * 40,
                    "source_url": "https://www.amz123.com/kx/ghi789",
                    "task": "policy-official",
                },
                {
                    "title": "亚马逊调整 FBA 入仓规则影响跨境卖家出货节奏",
                    "summary": "AMZ123获悉，亚马逊近日公布入仓规则调整。" + "x" * 40,
                    "source_url": "https://www.amz123.com/kx/ghi789",
                    "task": "crossborder-platform",
                },
            ]
        }
        out = _normalize_logistics_payload(payload)
        items = out.get("items", [])
        urls = [it["source_url"] for it in items]
        self.assertEqual(len(items), 1)
        self.assertEqual(urls, ["https://www.amz123.com/kx/ghi789"])
        # 归属首个出现的模块，避免 task 竞态
        self.assertEqual(items[0].get("task"), "policy-official")

    def test_slim_logistics_for_client_strips_body_text(self):
        from routes.briefing import _slim_logistics_for_client

        out = _slim_logistics_for_client({
            "items": [{
                "title": "测试标题",
                "summary": "摘要内容足够长",
                "body_text": "这是很长的正文" * 100,
                "analysis": "短分析",
                "ai_analysis": "x" * 600,
            }],
            "total": 1,
        })
        item = out["items"][0]
        self.assertNotIn("body_text", item)
        self.assertEqual(item["analysis"], "短分析")
        self.assertTrue(item["ai_analysis"].endswith("…"))
        self.assertLessEqual(len(item["ai_analysis"]), 501)

    def test_normalize_logistics_payload_dedupes_same_title_different_urls(self):
        """跨境知道等同题多 URL 连发，页面只保留一条。"""
        from routes.briefing import _normalize_logistics_payload

        payload = {
            "items": [
                {
                    "title": "全球智能手机Q2均价创纪录，苹果营收份额达49%",
                    "summary": "2026年第二季度全球智能手机行业营收同比增7%至1090亿美元，出货量下滑。" + "详" * 20,
                    "source_url": "https://www.ikjzd.com/news/668196",
                    "task": "crossborder-platform",
                },
                {
                    "title": "全球智能手机Q2均价创纪录，苹果营收份额达49%",
                    "summary": "2026年第二季度全球智能手机行业营收同比增7%至1090亿美元，出货量下滑。" + "详" * 20,
                    "source_url": "https://www.ikjzd.com/news/668195",
                    "task": "crossborder-platform",
                },
            ]
        }
        out = _normalize_logistics_payload(payload)
        items = out.get("items", [])
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source_url"], "https://www.ikjzd.com/news/668196")

    def test_normalize_logistics_payload_drops_safedog_challenge_summary(self):
        from routes.briefing import _normalize_logistics_payload

        payload = {
            "items": [
                {
                    "title": "古巴航空燃油短缺，俄古复航谈判受阻",
                    "summary": "服务器安全狗防护验证页面 网站访问认证，点击链接后将跳转到访问页面。" + "x" * 20,
                    "source_url": "https://www.ikjzd.com/news/668100",
                    "task": "crossborder-platform",
                },
                {
                    "title": "意大利7月工业产出回升",
                    "summary": "意大利国家统计局公布7月工业产出环比回升，制造业订单改善。" + "详" * 20,
                    "source_url": "https://www.ikjzd.com/news/668101",
                    "task": "crossborder-platform",
                },
            ]
        }
        out = _normalize_logistics_payload(payload)
        titles = [it["title"] for it in out.get("items", [])]
        self.assertNotIn("古巴航空燃油短缺，俄古复航谈判受阻", titles)
        self.assertIn("意大利7月工业产出回升", titles)

    def test_enrich_one_skips_amz123_kx_detail_fetch(self):
        # /kx/{id} 是 SPA 详情页，正文抽不到反而把摘要洗没；无论长短都应跳过
        import asyncio
        from routes.scrape import _enrich_one
        from models import RawArticle

        article = RawArticle(
            title="亚马逊调整 FBA 入仓规则影响跨境卖家出货节奏",
            url="https://www.amz123.com/kx/ghi789",
            content_snippet="[发布日期: 2026-07-21]\n\n短摘要",
        )

        async def _noop(*a, **kw):
            raise AssertionError("amz123 /kx/ 不应触发详情页抓取")

        result = asyncio.run(_enrich_one(article, _noop))
        self.assertIs(result, article)
        self.assertIn("短摘要", result.content_snippet)


if __name__ == "__main__":
    unittest.main()
