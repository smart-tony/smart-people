"""客户经营 BI：公网入口在 /customer-bi/，与日报页面解耦。"""
import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _test_bootstrap  # noqa: F401,E402


class CustomerBiRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        import server

        cls.client = TestClient(server.app)
        cls.web = ROOT / "customer_bi" / "web"

    def test_redirect_adds_trailing_slash(self):
        resp = self.client.get("/customer-bi", follow_redirects=False)
        self.assertIn(resp.status_code, (302, 307))
        self.assertEqual(resp.headers.get("location"), "/customer-bi/")

    def test_index_is_lightweight_async_bundle(self):
        if not (self.web / "index.html").is_file():
            self.skipTest("customer_bi/web 未构建")
        resp = self.client.get("/customer-bi/")
        self.assertEqual(resp.status_code, 200)
        self.assertLess(len(resp.content), 500_000, "首屏 HTML 应远小于旧版 14MB")
        self.assertIn(b"async-customers", resp.content)
        self.assertIn(b"ensureCustomersLoaded", resp.content)

    def test_customers_json_complete(self):
        if not (self.web / "data" / "customers.json").is_file():
            self.skipTest("customers.json 未构建")
        resp = self.client.get("/customer-bi/data/customers.json")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIsInstance(data, list)
        self.assertGreater(len(data), 1000)

    def test_daily_still_ok(self):
        resp = self.client.get("/daily")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("晨间星闻", resp.text)


if __name__ == "__main__":
    unittest.main()
