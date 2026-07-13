import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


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
