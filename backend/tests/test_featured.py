import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _test_bootstrap  # noqa: F401,E402  重定向 weeks.db/hot.db 到临时库


class FeaturedScoringTest(unittest.TestCase):
    def test_fragment_summary_filtered(self):
        from featured import _is_fragment_summary

        self.assertTrue(_is_fragment_summary("e）正式上线IPI 3.0"))
        self.assertFalse(_is_fragment_summary("美国 CPSC 联合 CBP 启用 PGA eFiling 电子申报。"))

    def test_score_candidate_prefers_customs_theme(self):
        from featured import score_candidate

        item = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 明确三个月缓冲期。",
            "source_url": "https://mjzj.com/article/fry2x444vhts",
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "ai_score": 5.0,
        }
        scored = score_candidate(item)
        self.assertEqual(scored["theme"], "清关合规")
        self.assertGreater(scored["featured_score"], 80)

    def test_sales_noise_excluded_from_featured(self):
        from featured import _passes_hard_filters

        soft = {
            "title": "俄罗斯二手市场迎来爆发！Wildberries 上线货到付款",
            "summary": "WB Resale C2C 二手交易服务升级。",
            "source_url": "https://www.chwang.com/news/207650290546",
            "task_type": "logistics-daily",
        }
        brand = {
            "title": "预判落地：出海硬件价格战开打，白牌先离场｜Hermes品牌信号周报",
            "summary": "Anker 价格战，品牌周报。",
            "source_url": "https://www.cifnews.com/article/123",
            "task_type": "crossborder-platform",
        }
        crime = {
            "title": "世界海关 历时两年调查，巴拿马26名码头工人涉毒被捕！",
            "summary": "缉毒走私团伙可卡因。",
            "source_url": "https://www.5688.cn/news/abc",
            "task_type": "logistics-daily",
        }
        self.assertFalse(_passes_hard_filters(soft))
        self.assertFalse(_passes_hard_filters(brand))
        self.assertFalse(_passes_hard_filters(crime))

    def test_port_disruption_scores_as_sales_priority(self):
        from featured import score_candidate

        item = {
            "title": "霍尔木兹海峡又封了，苏伊士运河通行费即将大涨",
            "summary": "霍尔木兹海峡封锁导致航运受阻，苏伊士通行费上涨。",
            "source_url": "https://www.5688.cn/news/hormuz",
            "source_name": "物流巴巴",
            "task_type": "logistics-daily",
            "ai_score": 5.0,
        }
        scored = score_candidate(item)
        self.assertEqual(scored["theme"], "港口突发")
        self.assertGreaterEqual(scored["featured_priority"], 0)
        self.assertLessEqual(scored["featured_priority"], 1)

    def test_featured_response_falls_back_to_rules(self):
        from featured import get_featured_response

        payload = get_featured_response("2099-01-01")
        self.assertFalse(payload["finalized"])
        self.assertEqual(payload["source"], "rules")
        self.assertLessEqual(payload["total"], 5)

    def test_excluded_tasks_not_in_featured(self):
        from featured import FEATURED_TASKS, EXCLUDED_TASKS, _passes_hard_filters

        for task in ("by56-wiki", "ai-weekly"):
            self.assertNotIn(task, FEATURED_TASKS)
            self.assertIn(task, EXCLUDED_TASKS)
        item = {
            "title": "国际空运扣货怎么办",
            "summary": "百运百科沉淀的清关实操知识。",
            "source_url": "https://www.by56.com/wiki/abc",
            "task_type": "by56-wiki",
        }
        self.assertFalse(_passes_hard_filters(item))

    def test_classify_section_splits_policy_and_industry(self):
        from featured import classify_section

        self.assertEqual(classify_section({"task_type": "policy-official"}), "policy")
        self.assertEqual(classify_section({"task_type": "global-news"}), "policy")
        self.assertEqual(classify_section({"task_type": "logistics-daily"}), "industry")
        self.assertEqual(classify_section({"task_type": "shipping-port"}), "industry")

    def test_llm_unconfigured_falls_back_but_finalized(self):
        import featured
        from featured import _fallback_featured_item

        item = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期！",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，给予约三个月缓冲期。",
            "source_url": "https://mjzj.com/article/fry2x444vhts",
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "theme": "清关合规",
            "section": "industry",
        }

        orig = featured.load_llm_config
        featured.load_llm_config = lambda: {"api_key": "", "model": "deepseek-chat", "max_tokens": 700}
        try:
            out = featured.format_featured_item_with_llm(item)
        finally:
            featured.load_llm_config = orig

        self.assertTrue(out["finalized"])
        self.assertFalse(out["llm_ok"])
        self.assertIn("llm_error", out)

        manual = _fallback_featured_item(item)
        self.assertTrue(manual["finalized"])
        self.assertFalse(manual["llm_ok"])
        self.assertEqual(manual["impact"], "影响需结合原文人工确认。")

    def test_auto_format_skips_manual_finalized(self):
        import featured

        day = "2099-02-02"
        store = {
            "date": day,
            "finalized": True,
            "source": "manual",
            "items": [{"title": "人工定稿", "source_url": "https://example.com/a"}],
        }
        orig_load = featured.load_featured_store
        orig_build = featured.build_featured_candidates
        orig_finalize = featured.finalize_featured
        featured.load_featured_store = lambda date=None: store
        featured.build_featured_candidates = lambda date=None, limit=None: (_ for _ in ()).throw(
            AssertionError("should not build when manual")
        )
        featured.finalize_featured = lambda *a, **k: (_ for _ in ()).throw(
            AssertionError("should not finalize when manual")
        )
        try:
            result = featured.auto_format_featured(day)
        finally:
            featured.load_featured_store = orig_load
            featured.build_featured_candidates = orig_build
            featured.finalize_featured = orig_finalize
        self.assertTrue(result.get("skipped"))
        self.assertEqual(result.get("skip_reason"), "manual_finalized")

    def test_auto_format_calls_finalize_with_source_auto(self):
        import featured

        day = "2099-02-03"
        captured = {}

        def fake_build(date=None, limit=None):
            captured["limit"] = limit
            return [
                {"source_url": "https://example.com/1", "title": "港口停航"},
                {"source_url": "https://example.com/2", "title": "运价上涨"},
            ]

        def fake_finalize(urls, date=None, use_llm=True, source="manual", bypass_filters=False, force_llm=False, max_items=None):
            captured["urls"] = urls
            captured["date"] = date
            captured["use_llm"] = use_llm
            captured["source"] = source
            captured["force_llm"] = force_llm
            captured["max_items"] = max_items
            return {
                "date": date,
                "finalized": True,
                "source": source,
                "items": [{"title": "x", "llm_ok": True}],
                "missing_urls": [],
            }

        orig_load = featured.load_featured_store
        orig_build = featured.build_featured_candidates
        orig_finalize = featured.finalize_featured
        featured.load_featured_store = lambda date=None: None
        featured.build_featured_candidates = fake_build
        featured.finalize_featured = fake_finalize
        try:
            result = featured.auto_format_featured(day)
        finally:
            featured.load_featured_store = orig_load
            featured.build_featured_candidates = orig_build
            featured.finalize_featured = orig_finalize

        self.assertEqual(captured["source"], "auto")
        self.assertTrue(captured["use_llm"])
        self.assertEqual(captured["date"], day)
        self.assertEqual(captured["max_items"], 8)
        self.assertEqual(captured["limit"], 16)
        self.assertEqual(len(captured["urls"]), 2)
        self.assertEqual(result["source"], "auto")

    def test_finalize_featured_marks_missing_and_skips_excluded(self):
        import featured

        mjzj_url = "https://mjzj.com/article/fry2x444vhts"
        mjzj_item = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期！",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
            "source_url": mjzj_url,
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "ai_score": 5.0,
        }

        def fake_lookup(urls, date=None):
            return {mjzj_url: mjzj_item}

        def fake_format(item):
            return featured._fallback_featured_item(item, llm_error="test-no-llm")

        def fake_passes(item, weights=None):
            # 只放行行业+政策候选，百科 url 模拟被硬过滤排除
            url = item.get("source_url", "")
            if "by56.com/wiki" in url:
                return False
            return True

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_passes = featured._passes_hard_filters
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured._passes_hard_filters = fake_passes
        featured.save_featured_store = lambda payload, date=None: payload
        try:
            result = featured.finalize_featured(
                [
                    mjzj_url,
                    "https://example.com/missing",
                    "https://www.by56.com/wiki/abc",
                ],
                date="2099-01-01",
                use_llm=True,
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured._passes_hard_filters = orig_passes
            featured.save_featured_store = orig_save

        self.assertEqual(result["date"], "2099-01-01")
        self.assertEqual(len(result["items"]), 1)
        self.assertEqual(result["items"][0]["source_url"], mjzj_url)
        self.assertIn("https://example.com/missing", result["missing_urls"])
        self.assertIn("https://www.by56.com/wiki/abc", result["missing_urls"])

    def test_finalize_bypass_filters_keeps_excluded_item(self):
        """手动勾选模式：bypass_filters=True 时，硬过滤排除的条目也保留。"""
        import featured

        mjzj_url = "https://mjzj.com/article/fry2x444vhts"
        wiki_url = "https://www.by56.com/wiki/abc"
        mjzj_item = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期！",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
            "source_url": mjzj_url,
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "ai_score": 5.0,
        }
        wiki_item = {
            "title": "国际空运扣货怎么办",
            "summary": "百运百科沉淀的清关实操知识。",
            "source_url": wiki_url,
            "task_type": "by56-wiki",
        }

        def fake_lookup(urls, date=None):
            return {mjzj_url: mjzj_item, wiki_url: wiki_item}

        def fake_format(item):
            return featured._fallback_featured_item(item, llm_error="test-no-llm")

        def fake_passes(item, weights=None):
            return "by56.com/wiki" not in item.get("source_url", "")

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_passes = featured._passes_hard_filters
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured._passes_hard_filters = fake_passes
        featured.save_featured_store = lambda payload, date=None: payload
        try:
            result = featured.finalize_featured(
                [mjzj_url, wiki_url],
                date="2099-01-01",
                use_llm=True,
                bypass_filters=True,
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured._passes_hard_filters = orig_passes
            featured.save_featured_store = orig_save

        urls = [it["source_url"] for it in result["items"]]
        self.assertIn(mjzj_url, urls)
        self.assertIn(wiki_url, urls)  # bypass 后被硬过滤的条目也保留
        self.assertEqual(result["missing_urls"], [])

    def test_lookup_today_items_falls_back_to_get_item_by_url(self):
        """勾选池 fallback 补位稿不在「今日入库」时，定稿仍可按 url 全库回退查找。"""
        import featured
        from unittest.mock import patch

        fallback_url = "https://example.com/fallback-story"
        fallback_item = {
            "title": "历史补位稿",
            "summary": "某模块今日抓不够时 logistics fallback 展示的旧稿。",
            "source_url": fallback_url,
            "task_type": "logistics-daily",
        }
        wiki_url = "https://www.by56.com/wiki/old"

        with patch.object(featured, "get_today_items", return_value=[]):
            with patch.object(featured, "get_item_by_url") as mock_get:
                mock_get.side_effect = lambda url: {
                    fallback_url: fallback_item,
                    wiki_url: {
                        "title": "百科",
                        "summary": "百运百科",
                        "source_url": wiki_url,
                        "task_type": "by56-wiki",
                    },
                }.get(url)
                found = featured._lookup_today_items_by_urls(
                    [fallback_url, wiki_url], date="2099-01-01"
                )

        self.assertIn(fallback_url, found)
        self.assertNotIn(wiki_url, found)
        self.assertEqual(found[fallback_url]["title"], "历史补位稿")

    def test_build_featured_pool_aligns_with_daily_no_featured_exclude(self):
        """全量池与 daily 对齐：不标精选 excluded；食品过滤仍生效。"""
        import featured

        day = "2099-03-03"
        items = [
            {
                "title": "注意！美 CPSC 新政给到三个月缓冲期",
                "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
                "source_url": "https://mjzj.com/a",
                "source_name": "卖家之家",
                "task_type": "crossborder-platform",
                "ai_score": 8.0,
            },
            {
                # 精选硬过滤会排除「二手」，但 daily 对齐后仍应保留（可勾选）
                "title": "俄罗斯二手市场迎来爆发！Wildberries 上线货到付款",
                "summary": "WB Resale C2C 二手交易服务升级，货到付款已开放，卖家物流时效受影响需关注。",
                "source_url": "https://www.chwang.com/b",
                "task_type": "logistics-daily",
                "ai_score": 5.0,
            },
            {
                # daily 食品过滤应剔除
                "title": "欧盟首次对华农食产品启动反倾销调查，北京鸭案影响中欧贸易",
                "summary": "欧盟对华农食产品与北京鸭启动反倾销调查，食品进出口链条受影响。",
                "source_url": "https://www.wl123.com/food-case",
                "task_type": "policy-official",
                "ai_score": 7.0,
            },
            {
                # 含「战争」：精选硬过滤会排除，daily 对齐后应保留
                "title": "敖德萨商船遇袭致5死12伤，黑海航运安全急剧恶化",
                "summary": "敖德萨附近商船遇袭导致伤亡，黑海航运安全形势急剧恶化，出货与保险成本承压。",
                "source_url": "https://www.5688.cn/news/odessa",
                "source_name": "物流巴巴",
                "task_type": "logistics-daily",
                "ai_score": 9.0,
                "body_text": "黑海航运因战争冲突风险上升，船公司绕航。",
            },
        ]

        orig_get = featured.get_today_items
        featured.get_today_items = lambda task_types=None, limit=200, date="": items
        try:
            pool = featured.build_featured_pool(day)
        finally:
            featured.get_today_items = orig_get

        urls = {p["source_url"] for p in pool}
        self.assertIn("https://mjzj.com/a", urls)
        self.assertIn("https://www.chwang.com/b", urls)  # 二手：精选会排除，池子保留
        self.assertIn("https://www.5688.cn/news/odessa", urls)  # 战争词：池子保留
        self.assertNotIn("https://www.wl123.com/food-case", urls)  # 食品：与 daily 一致剔除
        self.assertTrue(all(p.get("excluded") is False for p in pool))
        self.assertEqual(len(pool), 3)

    def test_finalize_reuses_unchanged_items_and_formats_only_new(self):
        """增量定稿：未改 url 复用旧排版，只对新 url 调 LLM。"""
        import featured

        day = "2099-04-04"
        url_a = "https://mjzj.com/article/reuse-a"
        url_b = "https://mjzj.com/article/new-b"
        item_a = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期！",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
            "source_url": url_a,
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "ai_score": 5.0,
        }
        item_b = {
            "title": "霍尔木兹海峡又封了，苏伊士运河通行费即将大涨",
            "summary": "霍尔木兹海峡封锁导致航运受阻，苏伊士通行费上涨。",
            "source_url": url_b,
            "source_name": "物流巴巴",
            "task_type": "logistics-daily",
            "ai_score": 5.0,
        }
        prev_a = {
            "source_url": url_a,
            "title": "旧标题-已排版",
            "what_happened": "旧发生了什么内容足够长用于复用。",
            "impact": "旧影响",
            "llm_ok": True,
            "finalized": True,
        }
        format_calls = []

        def fake_lookup(urls, date=None):
            return {url_a: item_a, url_b: item_b}

        def fake_format(item):
            format_calls.append(item.get("source_url"))
            return featured._fallback_featured_item(item, llm_error="test-no-llm")

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_load = featured.load_featured_store
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured.save_featured_store = lambda payload, date=None: payload
        featured.load_featured_store = lambda date=None: {
            "date": day,
            "finalized": True,
            "source": "manual",
            "items": [prev_a],
        }
        try:
            result = featured.finalize_featured(
                [url_a, url_b], date=day, use_llm=True, force_llm=False
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured.save_featured_store = orig_save
            featured.load_featured_store = orig_load

        self.assertEqual(result["reused_count"], 1)
        self.assertEqual(result["llm_fresh_count"], 1)
        self.assertEqual(format_calls, [url_b])  # 只对新条目调 LLM
        by_url = {it["source_url"]: it for it in result["items"]}
        self.assertEqual(by_url[url_a]["title"], "旧标题-已排版")
        self.assertTrue(by_url[url_a].get("reused"))

    def test_finalize_force_llm_skips_reuse(self):
        """force_llm=True 时即使 url 未变也重新排版。"""
        import featured

        day = "2099-04-05"
        url_a = "https://mjzj.com/article/force-a"
        item_a = {
            "title": "注意！美 CPSC 新政给到三个月缓冲期！",
            "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
            "source_url": url_a,
            "source_name": "卖家之家",
            "task_type": "crossborder-platform",
            "ai_score": 5.0,
        }
        format_calls = []

        def fake_lookup(urls, date=None):
            return {url_a: item_a}

        def fake_format(item):
            format_calls.append(item.get("source_url"))
            return featured._fallback_featured_item(item, llm_error="test-no-llm")

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_load = featured.load_featured_store
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured.save_featured_store = lambda payload, date=None: payload
        featured.load_featured_store = lambda date=None: {
            "date": day,
            "finalized": True,
            "items": [{
                "source_url": url_a,
                "title": "旧标题",
                "what_happened": "旧内容足够长用于本应复用。",
                "impact": "旧影响",
                "finalized": True,
            }],
        }
        try:
            result = featured.finalize_featured(
                [url_a], date=day, use_llm=True, force_llm=True
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured.save_featured_store = orig_save
            featured.load_featured_store = orig_load

        self.assertEqual(result["reused_count"], 0)
        self.assertEqual(result["llm_fresh_count"], 1)
        self.assertEqual(format_calls, [url_a])
        self.assertTrue(result.get("force_llm"))

    def test_pool_from_items_no_double_filter_keeps_truncated_title_item(self):
        """主路径信任 logistics 结果：标题被截断、溢出前置到 summary 的条目不被二次清洗误杀。"""
        import featured

        # 模拟 logistics normalize 后的输出：title 已截断，summary 开头是标题溢出部分
        long_title = (
            "注意！美 CPSC 联合 CBP 启用 PGA eFiling 新政给到三个月缓冲期执行细则细则细则细则细则"
        )
        truncated_title = "注意！美 CPSC 联合 CBP 启用 PGA eFiling 新政给到三个月缓冲期…"
        overflow = "细则细则细则细则"
        summary_after_truncation = (
            overflow + " CSMS 公告明确三个月缓冲期执行细则，跨境卖家需关注合规变化。"
        )
        logistics_items = [
            {
                "title": truncated_title,  # 已被 logistics 截断
                "summary": summary_after_truncation,  # 开头是溢出的标题片段
                "source_url": "https://mjzj.com/a",
                "source_name": "卖家之家",
                "task_type": "crossborder-platform",
                "ai_score": 7.0,
                "tags": ["合规"],
            }
        ]

        pool = featured.build_featured_pool_from_items(logistics_items, already_filtered=True)
        self.assertEqual(len(pool), 1)
        self.assertEqual(pool[0]["source_url"], "https://mjzj.com/a")
        # 不应因二次清洗把 summary 开头的 overflow 删掉导致整条被丢
        self.assertIn(overflow, pool[0]["summary"])

    def test_pool_from_items_filters_non_featured_tasks(self):
        """主路径仍剔除百科/科技等非 FEATURED_TASKS，且 url 无效条目不入池。"""
        import featured

        logistics_items = [
            {"title": "行业A", "summary": "摘要内容足够长用于通过daily过滤。", "source_url": "https://a.com/1",
             "task_type": "logistics-daily", "ai_score": 5.0},
            {"title": "百科B", "summary": "百科摘要内容足够长用于通过daily过滤。", "source_url": "https://a.com/2",
             "task_type": "by56-wiki", "ai_score": 5.0},
            {"title": "无效C", "summary": "无效URL条目摘要内容足够长。", "source_url": "#",
             "task_type": "logistics-daily", "ai_score": 5.0},
        ]
        pool = featured.build_featured_pool_from_items(logistics_items, already_filtered=True)
        urls = {p["source_url"] for p in pool}
        self.assertIn("https://a.com/1", urls)
        self.assertNotIn("https://a.com/2", urls)  # 百科不入池
        self.assertNotIn("#", urls)  # 无效 url 不入池

    def test_pool_from_raw_db_items_applies_daily_filters(self):
        """回退路径（DB 原始数据）走 _passes_daily_ops_filters：食品/招聘被剔除。"""
        import featured

        raw_items = [
            {"title": "欧盟首次对华农食产品启动反倾销调查", "summary": "欧盟对华农食产品与北京鸭启动反倾销调查，食品进出口链条受影响。",
             "source_url": "https://www.wl123.com/food-case", "task_type": "policy-official", "ai_score": 7.0},
            {"title": "某物流公司高薪诚聘报关员多名", "summary": "高薪诚聘报关员多名待遇从优欢迎投递简历。",
             "source_url": "https://www.wl123.com/job", "task_type": "logistics-daily", "ai_score": 5.0},
            {"title": "美 CPSC 新政给到三个月缓冲期", "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
             "source_url": "https://mjzj.com/a", "task_type": "crossborder-platform", "ai_score": 8.0},
        ]
        pool = featured.build_featured_pool_from_items(raw_items, already_filtered=False)
        urls = {p["source_url"] for p in pool}
        self.assertIn("https://mjzj.com/a", urls)
        self.assertNotIn("https://www.wl123.com/food-case", urls)  # 食品剔除
        self.assertNotIn("https://www.wl123.com/job", urls)  # 招聘剔除

    def test_screen_rejects_company_promo_keeps_hard_news(self):
        """LLM 审核：拒绝公司 about 推广，保留行业干货。"""
        import featured

        promo_url = "https://www.ourcargo.com/about.html"
        news_url = "https://www.5688.cn/news/port-disruption"
        candidates = [
            {
                "title": "咔咕网推一站式跨境物流服务覆盖海陆空铁",
                "summary": "咔咕网为外贸企业提供一站式跨境物流服务，涵盖海陆空铁。",
                "source_url": promo_url,
                "source_name": "航运港口｜咔咕网",
                "task_type": "shipping-port",
                "theme": "平台物流",
                "featured_score": 90,
            },
            {
                "title": "安特卫普港毒气泄漏致四大码头停摆",
                "summary": "安特卫普港毒气泄漏导致四大码头停摆，出货将延误。",
                "source_url": news_url,
                "source_name": "物流巴巴",
                "task_type": "shipping-port",
                "theme": "港口突发",
                "featured_score": 100,
            },
        ]

        def fake_llm(items):
            return {
                promo_url: "reject",
                news_url: "keep",
            }

        orig = featured._call_featured_screen_llm
        featured._call_featured_screen_llm = fake_llm
        try:
            kept, meta = featured.screen_featured_candidates_with_llm(
                candidates, date="2099-07-17", use_cache=False
            )
        finally:
            featured._call_featured_screen_llm = orig

        urls = {c["source_url"] for c in kept}
        self.assertIn(news_url, urls)
        self.assertNotIn(promo_url, urls)
        self.assertTrue(meta.get("screened"))
        self.assertEqual(meta.get("rejected_count"), 1)

    def test_screen_llm_failure_falls_back_to_all_candidates(self):
        """LLM 失败时不挡整批，原样返回候选。"""
        import featured

        candidates = [
            {
                "title": "美 CPSC 新政缓冲期",
                "summary": "CPSC 联合 CBP 启用 PGA eFiling。",
                "source_url": "https://mjzj.com/a",
                "task_type": "crossborder-platform",
            }
        ]
        orig = featured._call_featured_screen_llm
        featured._call_featured_screen_llm = lambda items: None
        try:
            kept, meta = featured.screen_featured_candidates_with_llm(
                candidates, date="2099-07-18", use_cache=False
            )
        finally:
            featured._call_featured_screen_llm = orig

        self.assertEqual(len(kept), 1)
        self.assertFalse(meta.get("screened"))
        self.assertEqual(meta.get("skipped"), "llm_unavailable_or_failed")

    def test_build_candidates_applies_llm_screen(self):
        """评分候选构建会走 LLM 审核，广告不进 Top 候选。"""
        import featured

        day = "2099-07-19"
        promo_url = "https://www.ourcargo.com/about.html"
        news_url = "https://mjzj.com/cpsc"
        items = [
            {
                "title": "咔咕网推一站式跨境物流服务覆盖海陆空铁",
                "summary": "咔咕网依托专业团队提供一站式跨境物流服务覆盖海陆空铁查价订舱。",
                "source_url": promo_url,
                "source_name": "咔咕网",
                "task_type": "shipping-port",
                "ai_score": 9.0,
                "body_text": "港口运价舱位清关合规出货风险说明足够长用于主题命中。",
            },
            {
                "title": "注意！美 CPSC 新政给到三个月缓冲期",
                "summary": "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
                "source_url": news_url,
                "source_name": "卖家之家",
                "task_type": "crossborder-platform",
                "ai_score": 8.0,
            },
        ]

        def fake_llm(cands):
            return {promo_url: "reject", news_url: "keep"}

        orig_get = featured.get_today_items
        orig_llm = featured._call_featured_screen_llm
        featured.get_today_items = lambda task_types=None, limit=200, date="": items
        featured._call_featured_screen_llm = fake_llm
        try:
            cands = featured.build_featured_candidates(date=day, limit=15, screen_with_llm=True)
        finally:
            featured.get_today_items = orig_get
            featured._call_featured_screen_llm = orig_llm

        urls = {c["source_url"] for c in cands}
        self.assertIn(news_url, urls)
        self.assertNotIn(promo_url, urls)

    def test_build_candidates_backfills_after_llm_rejects(self):
        """短名单被 LLM 大量剔除后，从短名单之外的规则高分项回填到目标条数。"""
        import featured

        day = "2099-07-20"
        promo_urls = [f"https://promo.example.com/a{i}" for i in range(2)]
        backfill_urls = [f"https://mjzj.com/news-{i}" for i in range(3)]
        items = []
        for i, url in enumerate(promo_urls):
            items.append({
                "title": f"咔咕网一站式跨境物流服务推广{i}",
                "summary": "咔咕网依托专业团队提供一站式跨境物流服务覆盖海陆空铁查价订舱。",
                "source_url": url,
                "source_name": "咔咕网",
                "task_type": "shipping-port",
                "ai_score": 9.0 - i * 0.1,
                "body_text": "港口运价舱位清关合规出货风险说明足够长用于主题命中。",
            })
        for i, url in enumerate(backfill_urls):
            items.append({
                "title": [
                    "注意！美 CPSC 新政缓冲期细则正式发布实施",
                    "欧盟碳边境调节机制报关新要求今起执行",
                    "CBP 舱单申报时限再收紧影响卸船安排",
                ][i],
                "summary": [
                    "CPSC 联合 CBP 启用 PGA eFiling，CSMS 公告明确三个月缓冲期执行细则。",
                    "欧盟 CBAM 对部分进口商品增加碳申报字段，报关资料需同步更新。",
                    "CBP 将舱单申报截止时间提前，晚申报可能影响卸船与提货时效。",
                ][i],
                "source_url": url,
                "source_name": "卖家之家",
                "task_type": "crossborder-platform",
                "ai_score": 7.0 - i * 0.1,
            })

        def fake_llm(cands):
            return {c["source_url"]: ("reject" if c["source_url"] in promo_urls else "keep") for c in cands}

        orig_get = featured.get_today_items
        orig_llm = featured._call_featured_screen_llm
        orig_weights = featured.load_featured_weights
        featured.get_today_items = lambda task_types=None, limit=200, date="": items
        featured._call_featured_screen_llm = fake_llm
        featured.load_featured_weights = lambda: {
            **orig_weights(),
            "screen_shortlist": 2,
            "max_candidates": 3,
            "min_theme_score": 0,
            "platform_logistics_max": 3,
            "theme_max": {"清关合规": 5, "港口突发": 5, "运价舱位": 5, "海关政策": 5},
            "event_clusters": [],
            "diversity_relax_once": False,
            "title_near_dup_ratio": 0.95,
        }
        try:
            cands = featured.build_featured_candidates(date=day, limit=3, screen_with_llm=True)
        finally:
            featured.get_today_items = orig_get
            featured._call_featured_screen_llm = orig_llm
            featured.load_featured_weights = orig_weights

        urls = [c["source_url"] for c in cands]
        self.assertEqual(len(urls), 3)
        self.assertEqual(set(urls), set(backfill_urls))
        for promo in promo_urls:
            self.assertNotIn(promo, urls)


class FeaturedPushFingerprintTest(unittest.TestCase):
    def test_fingerprint_detects_title_change(self):
        from featured import _featured_push_fingerprint

        base = {
            "finalized": True,
            "source": "auto",
            "items": [{"source_url": "https://e.com/a", "title": "A", "what_happened": "x", "impact": "y"}],
        }
        changed = {
            **base,
            "items": [{"source_url": "https://e.com/a", "title": "A2", "what_happened": "x", "impact": "y"}],
        }
        self.assertNotEqual(_featured_push_fingerprint(base), _featured_push_fingerprint(changed))

    def test_fingerprint_ignores_updated_at(self):
        from featured import _featured_push_fingerprint

        a = {"finalized": True, "source": "auto", "items": [], "updated_at": "t1"}
        b = {"finalized": True, "source": "auto", "items": [], "updated_at": "t2"}
        self.assertEqual(_featured_push_fingerprint(a), _featured_push_fingerprint(b))

    def test_empty_items_do_not_schedule_push(self):
        import featured
        from unittest.mock import patch

        calls = []
        day = "2099-08-01"
        with patch("featured.featured_path") as fp, patch(
            "featured.load_featured_store", return_value={}
        ), patch("featured.today_local", return_value=day):
            from pathlib import Path
            import tempfile

            tmp = Path(tempfile.mkdtemp()) / f"featured_{day}.json"
            fp.return_value = tmp
            with patch("smoke_notify.schedule_smoke_notify", side_effect=lambda r: calls.append(r)):
                featured.save_featured_store(
                    {"finalized": False, "source": "auto", "items": []}, date=day
                )
        self.assertEqual(calls, [])

    def test_auto_finalize_schedules_content_push(self):
        """auto 定稿后调度内容推送（14:00 定稿补推，非 5 条巡检）。"""
        import featured
        from unittest.mock import patch

        calls = []
        day = "2099-08-02"
        with patch("featured.featured_path") as fp, patch(
            "featured.load_featured_store", return_value={}
        ), patch("featured.today_local", return_value=day):
            from pathlib import Path
            import tempfile

            tmp = Path(tempfile.mkdtemp()) / f"featured_{day}.json"
            fp.return_value = tmp
            with patch("smoke_notify.schedule_smoke_notify", side_effect=lambda r: calls.append(r)):
                featured.save_featured_store(
                    {
                        "finalized": True,
                        "source": "auto",
                        "items": [{"source_url": "https://e.com/a", "title": "A"}],
                    },
                    date=day,
                )
        self.assertEqual(calls, ["精选更新（auto）"])

    def test_auto_non_finalized_does_not_schedule_push(self):
        import featured
        from unittest.mock import patch

        calls = []
        day = "2099-08-04"
        with patch("featured.featured_path") as fp, patch(
            "featured.load_featured_store", return_value={}
        ), patch("featured.today_local", return_value=day):
            from pathlib import Path
            import tempfile

            tmp = Path(tempfile.mkdtemp()) / f"featured_{day}.json"
            fp.return_value = tmp
            with patch("smoke_notify.schedule_smoke_notify", side_effect=lambda r: calls.append(r)):
                featured.save_featured_store(
                    {
                        "finalized": False,
                        "source": "auto",
                        "items": [{"source_url": "https://e.com/a", "title": "A"}],
                    },
                    date=day,
                )
        self.assertEqual(calls, [])

    def test_manual_finalize_schedules_push(self):
        import featured
        from unittest.mock import patch

        calls = []
        day = "2099-08-03"
        with patch("featured.featured_path") as fp, patch(
            "featured.load_featured_store", return_value={}
        ), patch("featured.today_local", return_value=day):
            from pathlib import Path
            import tempfile

            tmp = Path(tempfile.mkdtemp()) / f"featured_{day}.json"
            fp.return_value = tmp
            with patch("smoke_notify.schedule_smoke_notify", side_effect=lambda r: calls.append(r)):
                featured.save_featured_store(
                    {
                        "finalized": True,
                        "source": "manual",
                        "items": [{"source_url": "https://e.com/a", "title": "A"}],
                    },
                    date=day,
                )
        self.assertEqual(calls, ["精选更新（manual）"])

    def test_list_recent_finalized_dates(self):
        import featured
        from unittest.mock import patch

        today = "2099-08-01"
        # 今天：已定稿有条目 → 应返回
        today_store = {"finalized": True, "items": [{"source_url": "https://e.com/a"}]}
        # 昨天：未定稿 → 不返回
        yest_store = {"finalized": False, "items": [{"source_url": "https://e.com/b"}]}
        # 前天：已定稿但空条目 → 不返回
        before_store = {"finalized": True, "items": []}

        def fake_load(day):
            return {
                today: today_store,
                "2099-07-31": yest_store,
                "2099-07-30": before_store,
            }.get(day)

        with patch("featured.today_local", return_value=today), patch(
            "featured.load_featured_store", side_effect=fake_load
        ):
            dates = featured.list_recent_finalized_dates(3)
        self.assertEqual(dates, [today])

    def test_list_recent_finalized_dates_clamps_days(self):
        import featured
        from unittest.mock import patch

        with patch("featured.today_local", return_value="2099-08-01"), patch(
            "featured.load_featured_store", return_value=None
        ):
            # 负数/超大都应被钳制
            self.assertEqual(featured.list_recent_finalized_dates(-1), [])
            self.assertEqual(featured.list_recent_finalized_dates(999), [])


class FeaturedPushTopStoreTest(unittest.TestCase):
    def test_get_featured_push_top_reads_store_not_candidates(self):
        import featured

        day = "2099-09-01"
        store_items = [
            {
                "source_url": f"https://example.com/{i}",
                "title": f"中文标题{i}",
                "what_happened": "发生了什么内容足够长。",
                "impact": "业务影响说明。",
                "llm_ok": True,
                "finalized": True,
            }
            for i in range(8)
        ]
        store = {
            "date": day,
            "finalized": True,
            "source": "auto",
            "items": store_items,
        }

        def fail_build(*a, **k):
            raise AssertionError("push-top must not rebuild candidates")

        orig_load = featured.load_featured_store
        orig_build = featured.build_featured_candidates
        featured.load_featured_store = lambda date=None: store
        featured.build_featured_candidates = fail_build
        try:
            payload = featured.get_featured_push_top(day, limit=8)
        finally:
            featured.load_featured_store = orig_load
            featured.build_featured_candidates = orig_build

        self.assertTrue(payload["finalized"])
        self.assertEqual(payload["total"], 8)
        self.assertEqual(payload["items"][0]["title"], "中文标题0")
        self.assertTrue(all(it.get("llm_ok") for it in payload["items"]))

    def test_finalize_manual_backfills_to_push_max(self):
        import featured

        day = "2099-09-02"
        manual_urls = [f"https://mjzj.com/manual-{i}" for i in range(5)]
        backfill_urls = [f"https://mjzj.com/backfill-{i}" for i in range(3)]

        def fake_lookup(urls, date=None):
            out = {}
            for url in urls:
                out[url] = {
                    "title": f"注意！美 CPSC 新政给到三个月缓冲期！编号{url[-1]}",
                    "summary": f"CPSC 联合 CBP 启用 PGA eFiling，条目{url[-1]}执行细则说明。",
                    "source_url": url,
                    "source_name": "卖家之家",
                    "task_type": "crossborder-platform",
                    "ai_score": 5.0,
                }
            return out

        def fake_candidates(date=None, limit=None, screen_with_llm=True):
            rows = []
            for url in backfill_urls:
                rows.append({
                    "title": f"马士基宣布美线附加费上调并收紧舱位编号{url[-1]}",
                    "summary": f"美线运价与舱位变化说明，补位条目{url[-1]}，影响出货排期。",
                    "source_url": url,
                    "source_name": "卖家之家",
                    "task_type": "crossborder-platform",
                    "ai_score": 4.0,
                })
            return rows[: int(limit or 8)]

        format_calls = []

        def fake_format(item):
            format_calls.append(item.get("source_url"))
            return {
                **featured._fallback_featured_item(item, llm_error="test-no-llm"),
                "llm_ok": True,
                "title": f"排版-{item.get('source_url')}",
                "what_happened": f"发生了什么-{item.get('source_url')}-内容足够区分不同事件。",
            }

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_build = featured.build_featured_candidates
        orig_load = featured.load_featured_store
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured.save_featured_store = lambda payload, date=None: payload
        featured.build_featured_candidates = fake_candidates
        featured.load_featured_store = lambda date=None: None
        try:
            result = featured.finalize_featured(
                manual_urls,
                date=day,
                use_llm=True,
                source="manual",
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured.save_featured_store = orig_save
            featured.build_featured_candidates = orig_build
            featured.load_featured_store = orig_load

        urls = [it["source_url"] for it in result["items"]]
        self.assertEqual(len(urls), 8)
        self.assertEqual(urls[:5], manual_urls)
        for backfill in backfill_urls:
            self.assertIn(backfill, urls)
        self.assertEqual(result.get("push_backfill_count"), 3)

    def test_finalize_manual_reuses_prev_backfill_on_second_save(self):
        """同一天再次定稿（勾选不变）应复用补位 3 条，不再调 LLM。"""
        import featured

        day = "2099-09-03"
        manual_urls = [f"https://mjzj.com/manual-{i}" for i in range(5)]
        backfill_urls = [f"https://mjzj.com/backfill-{i}" for i in range(3)]
        prev_store = {
            "date": day,
            "finalized": True,
            "source": "manual",
            "items": [
                {
                    "source_url": url,
                    "title": f"已定稿独立事件编号{i}",
                    "what_happened": f"事件{i}发生了什么内容足够长用于复用，细节互不相同。",
                    "impact": f"业务影响说明{i}。",
                    "llm_ok": True,
                    "finalized": True,
                }
                for i, url in enumerate(manual_urls + backfill_urls)
            ],
        }

        def fake_lookup(urls, date=None):
            return {
                url: {
                    "title": f"注意！美 CPSC 新政给到三个月缓冲期！编号{url[-1]}",
                    "summary": f"CPSC 联合 CBP 启用 PGA eFiling，条目{url[-1]}执行细则说明。",
                    "source_url": url,
                    "source_name": "卖家之家",
                    "task_type": "crossborder-platform",
                    "ai_score": 5.0,
                }
                for url in urls
            }

        format_calls = []

        def fake_format(item):
            format_calls.append(item.get("source_url"))
            return featured._fallback_featured_item(item, llm_error="should-not-call")

        def fail_build(*a, **k):
            raise AssertionError("second finalize must reuse backfill, not rebuild candidates")

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_build = featured.build_featured_candidates
        orig_load = featured.load_featured_store
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured.save_featured_store = lambda payload, date=None: payload
        featured.build_featured_candidates = fail_build
        featured.load_featured_store = lambda date=None: prev_store
        try:
            result = featured.finalize_featured(
                manual_urls,
                date=day,
                use_llm=True,
                source="manual",
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured.save_featured_store = orig_save
            featured.build_featured_candidates = orig_build
            featured.load_featured_store = orig_load

        self.assertEqual(len(result["items"]), 8)
        self.assertEqual(result.get("llm_fresh_count"), 0)
        self.assertEqual(result.get("push_backfill_reused"), 3)
        self.assertEqual(result.get("reused_count"), 8)
        self.assertEqual(format_calls, [])

    def test_finalize_manual_backfill_without_llm_uses_fallback(self):
        import featured

        day = "2099-09-04"
        manual_urls = [f"https://mjzj.com/manual-{i}" for i in range(5)]
        backfill_urls = [f"https://mjzj.com/backfill-{i}" for i in range(3)]

        def fake_lookup(urls, date=None):
            return {
                url: {
                    "title": f"注意！美 CPSC 新政给到三个月缓冲期！编号{url[-1]}",
                    "summary": f"CPSC 联合 CBP 启用 PGA eFiling，条目{url[-1]}执行细则说明。",
                    "source_url": url,
                    "source_name": "卖家之家",
                    "task_type": "crossborder-platform",
                    "ai_score": 5.0,
                }
                for url in urls
            }

        def fake_candidates(date=None, limit=None, screen_with_llm=True):
            return [
                {
                    "title": f"马士基宣布美线附加费上调并收紧舱位编号{url[-1]}",
                    "summary": f"美线运价与舱位变化说明，补位条目{url[-1]}，影响出货排期。",
                    "source_url": url,
                    "source_name": "卖家之家",
                    "task_type": "crossborder-platform",
                    "ai_score": 4.0,
                }
                for url in backfill_urls
            ]

        orig_lookup = featured._lookup_today_items_by_urls
        orig_save = featured.save_featured_store
        orig_build = featured.build_featured_candidates
        orig_load = featured.load_featured_store
        featured._lookup_today_items_by_urls = fake_lookup
        featured.save_featured_store = lambda payload, date=None: payload
        featured.build_featured_candidates = fake_candidates
        featured.load_featured_store = lambda date=None: None
        try:
            result = featured.finalize_featured(
                manual_urls,
                date=day,
                use_llm=False,
                source="manual",
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.save_featured_store = orig_save
            featured.build_featured_candidates = orig_build
            featured.load_featured_store = orig_load

        self.assertEqual(len(result["items"]), 8)
        self.assertEqual(result.get("push_backfill_count"), 3)
        self.assertFalse(any(it.get("llm_ok") for it in result["items"]))


class FeaturedDiversityTest(unittest.TestCase):
    def _weights(self, **overrides):
        base = {
            "theme_max": {
                "港口突发": 2,
                "运价舱位": 2,
                "清关合规": 2,
                "平台物流": 1,
            },
            "event_clusters": [
                {
                    "id": "red_sea_hormuz",
                    "max": 2,
                    "keywords": ["霍尔木兹", "红海", "胡塞", "曼德海峡", "伊朗"],
                }
            ],
            "cluster_prefer_themes": [
                "运价舱位", "清关合规", "关税贸易", "港口突发", "出货风险",
            ],
            "platform_logistics_max": 1,
            "diversity_relax_once": True,
        }
        base.update(overrides)
        return base

    def test_event_cluster_keeps_prefer_themes_and_caps_at_two(self):
        from featured import _apply_diversity

        candidates = [
            {"source_url": "https://a/1", "title": "霍尔木兹港口停航", "summary": "霍尔木兹海峡封锁",
             "theme": "港口突发", "featured_score": 120, "ai_score": 9},
            {"source_url": "https://a/2", "title": "红海战火重燃", "summary": "胡塞袭击红海",
             "theme": "港口突发", "featured_score": 118, "ai_score": 8},
            {"source_url": "https://a/3", "title": "马士基霍尔木兹附加费", "summary": "对霍尔木兹货物加收附加费",
             "theme": "运价舱位", "featured_score": 110, "ai_score": 8},
            {"source_url": "https://a/4", "title": "曼德海峡未关闭", "summary": "红海复航不确定性",
             "theme": "运价舱位", "featured_score": 105, "ai_score": 7},
            {"source_url": "https://a/5", "title": "伊朗海运通道遭袭", "summary": "伊朗南北通道",
             "theme": "港口突发", "featured_score": 100, "ai_score": 7},
            {"source_url": "https://a/6", "title": "美 CPSC 新政缓冲期", "summary": "CPSC 联合 CBP eFiling",
             "theme": "清关合规", "featured_score": 95, "ai_score": 8},
            {"source_url": "https://a/7", "title": "海关总署新规解读", "summary": "海关政策更新",
             "theme": "海关政策", "featured_score": 90, "ai_score": 7},
            {"source_url": "https://a/8", "title": "SCFI 运价回落", "summary": "集运现货运价下跌",
             "theme": "运价舱位", "featured_score": 88, "ai_score": 6},
            {"source_url": "https://a/9", "title": "Section 301 关税延期", "summary": "USTR 关税贸易政策",
             "theme": "关税贸易", "featured_score": 86, "ai_score": 6},
            {"source_url": "https://a/10", "title": "出货时效双重承压", "summary": "履约延误与成本承压",
             "theme": "出货风险", "featured_score": 84, "ai_score": 6},
            {"source_url": "https://a/11", "title": "FDA 进口申报新要求", "summary": "清关合规缓冲期提醒",
             "theme": "清关合规", "featured_score": 82, "ai_score": 5},
        ]
        picked = _apply_diversity(
            candidates, 8, self._weights(diversity_relax_once=False)
        )
        urls = [p["source_url"] for p in picked]
        cluster_urls = {"https://a/1", "https://a/2", "https://a/3", "https://a/4", "https://a/5"}
        self.assertLessEqual(len(cluster_urls & set(urls)), 2)
        # 同簇优先运价：应保留马士基附加费；有异主题时不触发放宽
        self.assertIn("https://a/3", urls)
        self.assertIn("https://a/6", urls)
        self.assertGreaterEqual(len(picked), 6)
        self.assertLessEqual(len(picked), 8)
        port = sum(1 for p in picked if p["theme"] == "港口突发")
        freight = sum(1 for p in picked if p["theme"] == "运价舱位")
        self.assertLessEqual(port, 2)
        self.assertLessEqual(freight, 2)

    def test_theme_max_caps_same_theme(self):
        from featured import _apply_diversity

        titles = [
            "安特卫普港毒气泄漏四大码头停摆",
            "洛杉矶港卡车司机大罢工持续",
            "新加坡港台风预警船舶改航",
            "鹿特丹港集装箱堆场严重拥堵",
            "宁波舟山港桥吊故障临时限流",
        ]
        summaries = [
            "欧洲港口因事故导致出货延误",
            "美西港口劳工行动影响提货",
            "东南亚枢纽港口气象中断",
            "西北欧枢纽压港加剧",
            "华东口岸作业效率下降",
        ]
        candidates = [
            {
                "source_url": f"https://port/{i}",
                "title": titles[i],
                "summary": summaries[i],
                "theme": "港口突发",
                "featured_score": 100 - i,
                "ai_score": 5,
            }
            for i in range(5)
        ] + [
            {
                "source_url": "https://cpsc/1",
                "title": "美 CPSC 新政缓冲期",
                "summary": "CPSC 联合 CBP eFiling",
                "theme": "清关合规",
                "featured_score": 80,
                "ai_score": 5,
            }
        ]
        picked = _apply_diversity(
            candidates, 5, self._weights(event_clusters=[], diversity_relax_once=False)
        )
        self.assertEqual(sum(1 for p in picked if p["theme"] == "港口突发"), 2)
        self.assertIn("https://cpsc/1", [p["source_url"] for p in picked])

    def test_cluster_relax_when_pool_too_narrow(self):
        from featured import _apply_diversity

        # 全部同簇，无异主题可回填 → 放宽一次簇上限到 3
        candidates = [
            {
                "source_url": f"https://red/{i}",
                "title": f"红海局势{i}",
                "summary": "霍尔木兹与红海航运受阻",
                "theme": "港口突发" if i % 2 == 0 else "运价舱位",
                "featured_score": 100 - i,
                "ai_score": 5,
            }
            for i in range(4)
        ]
        picked = _apply_diversity(candidates, 4, self._weights())
        self.assertGreaterEqual(len(picked), 3)
        self.assertLessEqual(len(picked), 3)  # theme_max 港口2+运价2，但簇放宽后仍受 theme 限制；4条同簇最多3（relax max=3）

    def test_near_duplicate_titles_across_themes_deduped(self):
        """同源 301 稿即使主题不同（清关 vs 关税），也只保留 1 条。"""
        from featured import _apply_diversity

        candidates = [
            {
                "source_url": "https://mofcom.gov.cn/a",
                "title": "美对华加征12.5%301关税，中方坚决反对",
                "summary": "商务部回应美方加征关税",
                "theme": "清关合规",
                "featured_score": 128,
                "ai_score": 8,
            },
            {
                "source_url": "https://mofcom.gov.cn/b",
                "title": "美国对华加征12.5%301关税，商务部坚决反对",
                "summary": "商务部新闻发布会回应301关税",
                "theme": "关税贸易",
                "featured_score": 123,
                "ai_score": 7,
            },
            {
                "source_url": "https://mjzj.com/cpsc",
                "title": "CPSC电子申报中文指南发布",
                "summary": "卖家可参照两种路径通关",
                "theme": "清关合规",
                "featured_score": 120,
                "ai_score": 8,
            },
            {
                "source_url": "https://wl123.com/msc",
                "title": "MSC与达飞加征巴拿马运河附加费",
                "summary": "美东航线成本上涨",
                "theme": "运价舱位",
                "featured_score": 110,
                "ai_score": 7,
            },
        ]
        picked = _apply_diversity(
            candidates, 8, self._weights(event_clusters=[], diversity_relax_once=False)
        )
        urls = [p["source_url"] for p in picked]
        self.assertIn("https://mofcom.gov.cn/a", urls)  # 高分先入选
        self.assertNotIn("https://mofcom.gov.cn/b", urls)  # 近重复剔除
        self.assertIn("https://mjzj.com/cpsc", urls)
        self.assertIn("https://wl123.com/msc", urls)

    def test_fireworks_case_cluster_and_near_dup(self):
        """烟花爆竹案多源转载：簇上限 1，标题近重复也只留 1。"""
        from featured import _apply_diversity, _titles_near_duplicate

        self.assertTrue(
            _titles_near_duplicate(
                "上海3851万件烟花爆竹伪瞒报案宣判6人均获实刑",
                "上海海关通报烟花爆竹瞒报案6人获实刑",
            )
        )
        candidates = [
            {
                "source_url": "https://amz123.com/fw",
                "title": "上海3851万件烟花爆竹伪瞒报案宣判6人均获实刑",
                "summary": "上海海关查获烟花爆竹伪瞒报",
                "theme": "清关合规",
                "featured_score": 120,
                "ai_score": 8,
            },
            {
                "source_url": "https://wl123.com/fw",
                "title": "上海海关通报烟花爆竹瞒报案6人获实刑",
                "summary": "上海海关通报烟花爆竹瞒报案件",
                "theme": "清关合规",
                "featured_score": 115,
                "ai_score": 7,
            },
            {
                "source_url": "https://mjzj.com/cpsc",
                "title": "CPSC电子申报中文指南发布",
                "summary": "卖家可参照两种路径通关",
                "theme": "清关合规",
                "featured_score": 110,
                "ai_score": 8,
            },
        ]
        picked = _apply_diversity(
            candidates,
            8,
            self._weights(
                event_clusters=[
                    {
                        "id": "shanghai_fireworks_case",
                        "max": 1,
                        "keywords": ["烟花爆竹", "瞒报", "3851万"],
                    }
                ],
                diversity_relax_once=False,
                title_near_dup_ratio=0.68,
            ),
        )
        urls = [p["source_url"] for p in picked]
        self.assertIn("https://amz123.com/fw", urls)
        self.assertNotIn("https://wl123.com/fw", urls)
        self.assertIn("https://mjzj.com/cpsc", urls)


class FeaturedLlmContentDedupeTest(unittest.TestCase):
    def setUp(self):
        # 本类需要真正跑判重逻辑；bootstrap 默认 FEATURED_DISABLE_LLM_DEDUPE=1
        import os

        self._prev_disable = os.environ.get("FEATURED_DISABLE_LLM_DEDUPE")
        os.environ["FEATURED_DISABLE_LLM_DEDUPE"] = "0"

    def tearDown(self):
        import os

        if self._prev_disable is None:
            os.environ.pop("FEATURED_DISABLE_LLM_DEDUPE", None)
        else:
            os.environ["FEATURED_DISABLE_LLM_DEDUPE"] = self._prev_disable

    def test_featured_content_near_duplicate_on_what_happened(self):
        from featured import _featured_content_near_duplicate

        a = {
            "title": "eBay SpeedPAK调整美国关税政策新增附加税",
            "what_happened": "美国临时关税到期后，eBay SpeedPAK 对中国大陆及香港商品加征12.5%附加税。",
        }
        b = {
            "title": "eBay平台SpeedPAK关税政策更新说明",
            "what_happened": "美国临时关税到期后 eBay SpeedPAK 对中国大陆及香港商品统一加征12.5%附加税。",
        }
        self.assertTrue(_featured_content_near_duplicate(a, b))

    def test_finalize_skips_near_dup_after_format_and_backfills(self):
        """LLM 排版后若内容近重复，跳过并继续用后续候选填满。"""
        import featured

        items_by_url = {
            "https://a/1": {
                "title": "eBay SpeedPAK调整美国关税政策 新增12.5%附加税",
                "summary": "SpeedPAK对中国大陆及香港加征12.5%",
                "source_url": "https://a/1",
                "source_name": "amz123",
                "task_type": "crossborder-platform",
                "ai_score": 8.0,
                "theme": "关税贸易",
            },
            "https://a/2": {
                "title": "eBay SpeedPAK调整美国关税政策，新增12.5%长期附加税",
                "summary": "SpeedPAK对中国大陆及香港加征12.5%长期附加税",
                "source_url": "https://a/2",
                "source_name": "mjzj",
                "task_type": "crossborder-platform",
                "ai_score": 7.0,
                "theme": "关税贸易",
            },
            "https://a/3": {
                "title": "CPSC电子申报中文指南发布",
                "summary": "卖家可参照两种路径通关",
                "source_url": "https://a/3",
                "source_name": "mjzj",
                "task_type": "crossborder-platform",
                "ai_score": 7.0,
                "theme": "清关合规",
            },
        }

        def fake_lookup(urls, date=None):
            return {u: items_by_url[u] for u in urls if u in items_by_url}

        def fake_format(item):
            url = item.get("source_url")
            if url == "https://a/1":
                return {
                    **featured._fallback_featured_item(item),
                    "title": "eBay SpeedPAK调整美国关税政策 新增12.5%附加税",
                    "what_happened": "临时关税到期，SpeedPAK对中国大陆及香港加征12.5%附加税。",
                    "llm_ok": True,
                }
            if url == "https://a/2":
                return {
                    **featured._fallback_featured_item(item),
                    "title": "eBay SpeedPAK调整美国关税政策，新增12.5%长期附加税",
                    "what_happened": "临时关税到期后，SpeedPAK对中国大陆及香港统一加征12.5%附加税。",
                    "llm_ok": True,
                }
            return {
                **featured._fallback_featured_item(item),
                "title": "CPSC电子申报中文指南发布",
                "what_happened": "卖家可参照两种路径完成电子申报通关。",
                "llm_ok": True,
            }

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_passes = featured._passes_hard_filters
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured._passes_hard_filters = lambda item, weights=None: True
        featured.save_featured_store = lambda payload, date=None: payload
        try:
            result = featured.finalize_featured(
                ["https://a/1", "https://a/2", "https://a/3"],
                date="2099-08-01",
                use_llm=True,
                source="auto",
                max_items=2,
                force_llm=True,
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured._passes_hard_filters = orig_passes
            featured.save_featured_store = orig_save

        urls = [it["source_url"] for it in result["items"]]
        self.assertEqual(len(result["items"]), 2)
        self.assertIn("https://a/1", urls)
        self.assertNotIn("https://a/2", urls)
        self.assertIn("https://a/3", urls)
        self.assertIn("https://a/2", result.get("skipped_near_dup_urls") or [])

    def test_llm_dedupe_batch_keeps_first_of_same_event(self):
        from featured import llm_dedupe_featured_batch

        items = [
            {
                "source_url": "https://a/1",
                "title": "RCL取消中国至红海航次，额外成本由货主承担",
                "what_happened": "RCL 取消红海航次，成本转嫁货主。",
                "theme": "运价舱位",
            },
            {
                "source_url": "https://a/2",
                "title": "全球空运运价连续第五周下跌",
                "what_happened": "空运价格因腹舱增容连续下跌。",
                "theme": "运价舱位",
            },
            {
                "source_url": "https://a/3",
                "title": "RCL取消TS CHENNAI红海航次影响五大港口",
                "what_happened": "RCL 取消红海直挂，中国港口服务受影响。",
                "theme": "清关合规",
            },
        ]

        import featured

        orig = featured._call_featured_dedupe_llm
        featured._call_featured_dedupe_llm = lambda pool: {
            "keep_indexes": [1, 2],
            "drop": [{"index": 3, "duplicate_of": 1, "reason": "同为RCL取消红海航次"}],
        }
        try:
            kept, drops = llm_dedupe_featured_batch(
                items,
                weights={
                    "llm_dedupe_enabled": True,
                    "llm_dedupe_mode": "batch",
                    "llm_dedupe_max_items": 16,
                    "llm_dedupe_on_failure": "keep",
                },
            )
        finally:
            featured._call_featured_dedupe_llm = orig

        urls = [it["source_url"] for it in kept]
        self.assertEqual(urls, ["https://a/1", "https://a/2"])
        self.assertEqual(len(drops), 1)
        self.assertEqual(drops[0]["source_url"], "https://a/3")

    def test_llm_dedupe_batch_failure_keeps_all(self):
        from featured import llm_dedupe_featured_batch
        import featured

        items = [
            {"source_url": "https://a/1", "title": "标题甲足够长一点", "what_happened": "事实甲足够长用于判重测试。"},
            {"source_url": "https://a/2", "title": "标题乙足够长一点", "what_happened": "事实乙足够长用于判重测试。"},
        ]
        orig = featured._call_featured_dedupe_llm
        featured._call_featured_dedupe_llm = lambda pool: None
        try:
            kept, drops = llm_dedupe_featured_batch(
                items,
                weights={
                    "llm_dedupe_enabled": True,
                    "llm_dedupe_mode": "batch",
                    "llm_dedupe_on_failure": "keep",
                },
            )
        finally:
            featured._call_featured_dedupe_llm = orig
        self.assertEqual(len(kept), 2)
        self.assertEqual(drops, [])

    def test_finalize_runs_llm_dedupe_batch(self):
        import featured

        items_by_url = {
            f"https://a/{i}": {
                "title": f"注意！独立行业动态标题编号{i}足够长",
                "summary": f"摘要内容编号{i}足够长，满足硬过滤与主题命中。港口运价清关。",
                "source_url": f"https://a/{i}",
                "source_name": "卖家之家",
                "task_type": "crossborder-platform",
                "ai_score": 8.0 - i * 0.1,
                "theme": "清关合规",
            }
            for i in range(1, 4)
        }

        def fake_lookup(urls, date=None):
            return {u: items_by_url[u] for u in urls if u in items_by_url}

        def fake_format(item):
            url = item.get("source_url")
            return {
                **featured._fallback_featured_item(item),
                "title": f"排版标题-{url}",
                "what_happened": f"发生了什么-{url}-足够区分。",
                "llm_ok": True,
            }

        orig_lookup = featured._lookup_today_items_by_urls
        orig_format = featured.format_featured_item_with_llm
        orig_save = featured.save_featured_store
        orig_passes = featured._passes_hard_filters
        orig_dedupe = featured._call_featured_dedupe_llm
        featured._lookup_today_items_by_urls = fake_lookup
        featured.format_featured_item_with_llm = fake_format
        featured._passes_hard_filters = lambda item, weights=None: True
        featured.save_featured_store = lambda payload, date=None: payload
        featured._call_featured_dedupe_llm = lambda pool: {
            "keep_indexes": [1, 3],
            "drop": [{"index": 2, "duplicate_of": 1, "reason": "同事件"}],
        }
        try:
            result = featured.finalize_featured(
                ["https://a/1", "https://a/2", "https://a/3"],
                date="2099-08-02",
                use_llm=True,
                source="auto",
                max_items=3,
                force_llm=True,
            )
        finally:
            featured._lookup_today_items_by_urls = orig_lookup
            featured.format_featured_item_with_llm = orig_format
            featured._passes_hard_filters = orig_passes
            featured.save_featured_store = orig_save
            featured._call_featured_dedupe_llm = orig_dedupe

        urls = [it["source_url"] for it in result["items"]]
        self.assertEqual(urls, ["https://a/1", "https://a/3"])
        self.assertEqual(len(result.get("llm_dedupe_drops") or []), 1)

