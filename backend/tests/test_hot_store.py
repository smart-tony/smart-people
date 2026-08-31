import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _test_bootstrap  # noqa: F401,E402  重定向 hot.db 到临时库


class HotStoreTest(unittest.TestCase):
    def test_upsert_and_list_and_trend(self):
        import hot_store
        url = "https://hot-store-test.example/item-1"
        today = "2099-01-01"
        hot_store.upsert_hot_item(
            source_url=url, title="运价回落", content="SCFI 下跌",
            section="行业动态", task="logistics-daily", source_name="测试源",
            total_clicks=10, today_clicks=4, today_str=today,
        )
        # 同日再调一次，当日 clicks 被覆盖为最新值
        hot_store.upsert_hot_item(
            source_url=url, title="运价回落", content="SCFI 下跌",
            section="行业动态", task="logistics-daily", source_name="测试源",
            total_clicks=12, today_clicks=5, today_str=today,
        )
        items = hot_store.list_hot_items(limit=50)
        hit = [i for i in items if i["source_url"] == url]
        self.assertTrue(hit, "upsert 后应能查到")
        self.assertEqual(hit[0]["total_clicks"], 12)

        trend = hot_store.hot_item_trend(url, 30)
        self.assertTrue(trend)
        self.assertEqual(trend[0]["date"], today)
        self.assertEqual(trend[0]["clicks"], 5)  # 覆盖为最新值

    def test_empty_url_noop(self):
        import hot_store
        # 空 url 不应报错
        hot_store.upsert_hot_item(
            source_url="", title="x", content="", section="",
            task="", source_name="", total_clicks=0, today_clicks=0, today_str="2099-01-02",
        )
        self.assertEqual(hot_store.hot_item_trend("", 30), [])


if __name__ == "__main__":
    unittest.main()
