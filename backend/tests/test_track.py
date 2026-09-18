import sys
import unittest
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _test_bootstrap  # noqa: F401,E402  重定向 weeks.db/hot.db 到临时库


class TrackDBTest(unittest.TestCase):
    def test_insert_event_ignores_unknown_event(self):
        import db
        self.assertEqual(db.insert_event({"event": "bogus", "source_url": "x"}), 0)
        self.assertEqual(db.insert_event({"event": "", "source_url": "x"}), 0)
        # detail_open 已废弃，不再入库
        self.assertEqual(db.insert_event({"event": "detail_open", "source_url": "x"}), 0)

    def test_insert_event_truncates_and_writes_known(self):
        import db
        url = "https://test-track.example.com/item-click-known"
        rc = db.insert_event({
            "event": "item_click",
            "session_id": "s-test",
            "section": "行业动态",
            "source_url": url,
            "title": "T" * 500,
            "content": "C" * 3000,
            "content_date": "2099-01-01",
            "extra": {"k": "v"},
        })
        self.assertEqual(rc, 1)
        agg = db.query_events_aggregate(7)
        hit = [it for it in agg["top_items"] if it["url"] == url]
        self.assertTrue(hit, "插入的事件应出现在 top_items")
        self.assertEqual(len(hit[0]["title"]), 200)
        self.assertEqual(len(hit[0]["content"]), 1000)

    def test_standard_event_is_canonical_and_idempotent(self):
        import db

        event_id = "EVT_test_standard_0001"
        payload = {
            "event_name": "mn_card_click",
            "event_id": event_id,
            "event_time": "2099-01-01T08:00:00+08:00",
            "session_id": "SESS_standard",
            "page_id": "p_standard",
            "page_instance_id": "p_inst_standard",
            "news_date": "2099-01-01",
            "content_id": "nws_standard",
            "section_id": "行业动态",
            "position": 3,
            "detail_load_status": "success",
            "content_title": "标准事件",
            "content_body": "标准正文",
        }
        self.assertEqual(db.insert_event(payload), 1)
        self.assertEqual(db.insert_event(payload), 0, "相同 event_id 必须幂等")
        conn = db.get_db()
        try:
            row = conn.execute("SELECT * FROM events WHERE event_id = ?", (event_id,)).fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(row["event"], "item_click", "旧分析口径继续可用")
        self.assertEqual(row["event_name"], "mn_card_click")
        self.assertEqual(row["content_id"], "nws_standard")
        self.assertEqual(row["position"], 3)

    def test_configured_pg_failure_does_not_fallback_to_sqlite(self):
        import db
        import tracking_pg

        event_id = "EVT_pg_failure_no_fallback"
        original_enabled = tracking_pg.enabled
        original_insert = tracking_pg.insert_event
        tracking_pg.enabled = lambda: True
        tracking_pg.insert_event = lambda _row: (_ for _ in ()).throw(RuntimeError("pg unavailable"))
        try:
            self.assertEqual(db.insert_event({"event_name": "mn_page_view", "event_id": event_id}), -1)
        finally:
            tracking_pg.enabled = original_enabled
            tracking_pg.insert_event = original_insert
        conn = db.get_db()
        try:
            count = conn.execute("SELECT COUNT(*) FROM events WHERE event_id = ?", (event_id,)).fetchone()[0]
        finally:
            conn.close()
        self.assertEqual(count, 0)

    def test_query_events_aggregate_shape(self):
        import db
        agg = db.query_events_aggregate(7)
        for key in ("days", "totals", "top_items", "ctr_by_section", "ctr_by_source", "ctr_by_task"):
            self.assertIn(key, agg)
        self.assertEqual(agg["days"], 7)
        self.assertIn("total", agg["totals"])
        self.assertEqual(db.query_events_aggregate(99999)["days"], 90)

    def test_cleanup_old_events(self):
        import db
        # 边界：days 会被夹到 >=7，函数应可调用
        deleted = db.cleanup_old_events(7)
        self.assertIsInstance(deleted, int)

    def test_click_counts_by_urls_uses_business_day_bounds(self):
        """热门入库 today 按业务时区自然日统计，不用 UTC 日历日。"""
        import db
        from settings import local_date_bounds

        url = "https://test-track.example.com/local-day-count"
        day = "2099-06-15"
        start_utc, end_utc = local_date_bounds(day)
        conn = db.get_db()
        try:
            conn.execute("DELETE FROM events WHERE source_url = ?", (url,))
            conn.executemany(
                """
                INSERT INTO events
                (event_time, session_id, event, section, task, source_url, title, content, content_date, extra)
                VALUES (?, ?, 'item_click', '', '', ?, 't', '', ?, '{}')
                """,
                [
                    ("2099-06-15 02:00:00", "s1", url, day),
                    ("2099-06-14 18:00:00", "s2", url, day),
                    ("2099-06-14 15:00:00", "s3", url, day),
                ],
            )
            conn.commit()
        finally:
            conn.close()

        counts = db.click_counts_by_urls([url], day)
        self.assertEqual(counts[url]["total"], 3)
        self.assertEqual(counts[url]["today"], 2)
        self.assertLess(start_utc, "2099-06-14 18:00:00")
        self.assertGreater(end_utc, "2099-06-15 02:00:00")


class TrackRouteTest(unittest.TestCase):
    def test_track_endpoint_accepts_batch_and_returns_ok(self):
        from fastapi.testclient import TestClient
        import routes.track as track_mod
        import server

        calls = []

        def fake_insert(event):
            calls.append(event)
            return 1

        orig = track_mod.insert_event
        track_mod.insert_event = fake_insert
        try:
            client = TestClient(server.app)
            resp = client.post("/api/track", json={"events": [
                {
                    "event": "item_click",
                    "source_url": "https://x.example/a",
                    "title": "A",
                    "section": "行业动态",
                    "content": "摘要内容应写入顶层 content 字段",
                },
                {"event": "bogus", "source_url": "https://x.example/b"},
                {"event": "detail_open", "source_url": "https://x.example/c"},
            ]})
        finally:
            track_mod.insert_event = orig
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get("ok"))
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["event"], "item_click")
        self.assertEqual(calls[0]["content"], "摘要内容应写入顶层 content 字段")

    def test_track_body_content_roundtrip_to_db(self):
        """回归：前端必须把 content 放在顶层，才能写入 events.content。"""
        from fastapi.testclient import TestClient
        import server
        import db

        url = "https://test-track.example.com/content-roundtrip"
        client = TestClient(server.app)
        resp = client.post("/api/track", json={"events": [{
            "event": "item_click",
            "session_id": "s-roundtrip",
            "source_url": url,
            "title": "运价回落",
            "section": "行业动态",
            "content": "SCFI 指数下跌，美西线运价回落。",
            "extra": {},
        }]})
        self.assertEqual(resp.status_code, 200)
        agg = db.query_events_aggregate(7)
        hit = [it for it in agg["top_items"] if it["url"] == url]
        self.assertTrue(hit)
        self.assertIn("SCFI", hit[0]["content"])

    def test_track_endpoint_accepts_v1_standard_fields(self):
        from fastapi.testclient import TestClient
        from fastapi import FastAPI
        import routes.track as track_mod

        calls = []
        orig = track_mod.insert_event
        track_mod.insert_event = lambda event: calls.append(event) or 1
        try:
            app = FastAPI()
            app.include_router(track_mod.router)
            client = TestClient(app)
            resp = client.post("/api/track", json={"events": [{
                "event_name": "mn_detail_close",
                "event_id": "EVT_route_standard",
                "content_id": "nws_route_standard",
                "close_type": "overlay",
                "detail_duration_ms": 86000,
                "page_id": "p_route_standard",
            }]})
        finally:
            track_mod.insert_event = orig
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["event_name"], "mn_detail_close")
        self.assertEqual(calls[0]["detail_duration_ms"], 86000)

    def test_track_metrics_endpoint_exposes_low_cardinality_health(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import routes.track as track_mod

        app = FastAPI()
        app.include_router(track_mod.router)
        resp = TestClient(app).get("/api/track/metrics")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("morning_tracking_storage_up 1", resp.text)
        self.assertIn("morning_tracking_postgres_enabled 0", resp.text)
        self.assertNotIn("user_id", resp.text)
        self.assertNotIn("content_id", resp.text)

    def test_analytics_endpoint_shape(self):
        from fastapi.testclient import TestClient
        import server
        client = TestClient(server.app)
        resp = client.get("/api/admin/analytics?days=7")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data.get("ok"))
        for key in ("totals", "top_items", "ctr_by_section", "ctr_by_source", "ctr_by_task", "weight_suggestions"):
            self.assertIn(key, data)
        self.assertIn("min_clicks", data["weight_suggestions"])


if __name__ == "__main__":
    unittest.main()
