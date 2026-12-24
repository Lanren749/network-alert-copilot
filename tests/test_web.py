"""Web 层单测：接口能用，且界面绕不开既有治理规则。

重点不是页面长什么样，而是：
1. 网页跑出来的报告与命令行 run_batch 完全一致（同一入口，没有平行实现）；
2. 脏入参在边界被拒，不会进链路伪造结论；
3. 不提供发送通告 / 处置动作的接口。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.contracts import parse_batch  # noqa: E402
from src.orchestration.hierarchical_flow import run_batch  # noqa: E402
from web import service  # noqa: E402

try:
    from fastapi.testclient import TestClient

    from web.app import create_app
except (ImportError, RuntimeError):  # pragma: no cover - 未装 Web/测试依赖时保持旧测试可跑
    # starlette<1 的 TestClient 依赖 httpx，starlette>=1 改用 httpx2，缺任一都会在此抛错
    TestClient = None
    create_app = None


def _raw_batch() -> dict:
    return json.loads((ROOT / "data" / "alerts" / "batch-001.json").read_text(encoding="utf-8"))


@unittest.skipIf(TestClient is None, "未安装 fastapi/httpx，跳过 Web 层测试")
class TestWebApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(create_app())

    def test_healthz(self):
        res = self.client.get("/healthz")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "ok")
        self.assertEqual(res.json()["action_gate"], "human")

    def test_index_page_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("网络告警与故障处置", res.text)
        self.assertIn("/static/app.js", res.text)

    def test_policy_lists_six_agents(self):
        data = self.client.get("/api/policy").json()
        self.assertEqual(data["action_gate"], "human")
        self.assertEqual(len(data["agents"]), 6)

    def test_batches_listed(self):
        names = [row["name"] for row in self.client.get("/api/batches").json()["batches"]]
        self.assertIn("batch-001.json", names)
        self.assertIn("extra/a2_wireless.json", names)

    def test_analyze_server_batch_matches_cli(self):
        res = self.client.post("/api/analyze", json={"batch": "batch-001.json"})
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        report = payload["report"]
        expected = run_batch(parse_batch(_raw_batch()))

        self.assertEqual(payload["source"]["type"], "server_batch")
        self.assertEqual(report["batch_id"], expected["batch_id"])
        self.assertEqual(report["raw_alerts"], 40)
        self.assertEqual(report["event_count"], expected["event_count"])
        self.assertEqual(report["decision"], "human")
        self.assertEqual(report["action_gate"], "human")
        self.assertEqual(report["trace"], expected["trace"])
        self.assertEqual(report["notice_draft"], expected["notice_draft"])
        self.assertTrue(report["root_causes"])
        self.assertTrue(report["conflicts"])

    def test_analyze_uploaded_document(self):
        res = self.client.post("/api/analyze", json={"document": _raw_batch()})
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["source"]["type"], "upload")
        self.assertEqual(payload["report"]["raw_alerts"], 40)
        self.assertEqual(payload["report"]["event_count"], 22)

    def test_uploaded_empty_batch_still_human(self):
        doc = {"batch_id": "EMPTY", "window_start": "", "window_end": "", "alerts": []}
        res = self.client.post("/api/analyze", json={"document": doc})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["report"]["decision"], "human")

    def test_report_is_json_serialisable(self):
        report = self.client.post("/api/analyze", json={"batch": "batch-001.json"}).json()["report"]
        self.assertIsInstance(json.dumps(report, ensure_ascii=False), str)

    def test_missing_batch_id_rejected(self):
        doc = {"alerts": _raw_batch()["alerts"]}
        res = self.client.post("/api/analyze", json={"document": doc})
        self.assertEqual(res.status_code, 400)
        self.assertIn("batch_id", res.json()["detail"])

    def test_broken_alert_rejected(self):
        doc = {"batch_id": "BAD", "alerts": [{"alert_id": "A1", "ne": "gNB-1"}]}
        res = self.client.post("/api/analyze", json={"document": doc})
        self.assertEqual(res.status_code, 400)
        self.assertIn("缺字段", res.json()["detail"])

    def test_non_iso_time_rejected(self):
        doc = {
            "batch_id": "BAD-TIME",
            "alerts": [
                {
                    "alert_id": "A1",
                    "ne": "gNB-1",
                    "alarm_code": "W-RRU-VSWR",
                    "raised_at": "2026/12/24 09:00",
                }
            ],
        }
        res = self.client.post("/api/analyze", json={"document": doc})
        self.assertEqual(res.status_code, 400)
        self.assertIn("ISO 8601", res.json()["detail"])

    def test_zulu_time_accepted(self):
        doc = {
            "batch_id": "UTC-BATCH",
            "alerts": [
                {
                    "alert_id": "A1",
                    "ne": "OTN-9001",
                    "domain": "transport",
                    "alarm_code": "T-LOS",
                    "severity": "critical",
                    "raised_at": "2026-12-24T01:00:00Z",
                }
            ],
        }
        res = self.client.post("/api/analyze", json={"document": doc})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["report"]["raw_alerts"], 1)

    def test_path_traversal_rejected(self):
        res = self.client.post("/api/analyze", json={"batch": "../compression_rules.json"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("越界", res.json()["detail"])

    def test_unknown_batch_rejected(self):
        res = self.client.post("/api/analyze", json={"batch": "nope.json"})
        self.assertEqual(res.status_code, 400)

    def test_both_sources_rejected(self):
        res = self.client.post(
            "/api/analyze", json={"batch": "batch-001.json", "document": _raw_batch()}
        )
        self.assertEqual(res.status_code, 400)

    def test_neither_source_rejected(self):
        res = self.client.post("/api/analyze", json={})
        self.assertEqual(res.status_code, 400)

    def test_no_action_or_send_endpoint(self):
        """界面不能绕过治理：除 analyze 外没有写接口，也没有发送入口。"""

        app = create_app()
        writes = [
            (route.path, sorted(getattr(route, "methods", []) or []))
            for route in app.routes
            if "POST" in (getattr(route, "methods", set()) or set())
        ]
        self.assertEqual(writes, [("/api/analyze", ["POST"])])
        for path in ("send", "notify", "ack", "execute", "dispatch", "clear-alarm"):
            self.assertFalse(
                any(path in route.path for route in app.routes), f"不应存在 {path} 相关接口"
            )


@unittest.skipIf(TestClient is None, "未安装 fastapi/httpx，跳过 Web 层测试")
class TestWebLimits(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def test_too_many_alerts_rejected(self):
        alerts = [
            {
                "alert_id": f"A{i}",
                "ne": "gNB-1",
                "alarm_code": "W-RRU-VSWR",
                "raised_at": "2026-12-24T09:00:12+08:00",
            }
            for i in range(service.MAX_ALERTS + 1)
        ]
        with self.assertRaises(service.InputError):
            service.to_batch({"batch_id": "BIG", "alerts": alerts})

    def test_oversize_body_rejected(self):
        res = self.client.post(
            "/api/analyze",
            content=b"{}",
            headers={"content-length": str(9 * 1024 * 1024), "content-type": "application/json"},
        )
        self.assertEqual(res.status_code, 413)


class TestServiceGuards(unittest.TestCase):
    def test_analyze_runs_inside_worker_thread(self):
        """Web 在 worker 线程里跑链路也必须给出完整结论（信号超时自动降级）。"""

        import threading

        box: dict = {}

        def target() -> None:
            box["payload"] = service.analyze(batch_name="batch-001.json")

        thread = threading.Thread(target=target)
        thread.start()
        thread.join()

        payload = box["payload"]
        self.assertEqual(payload["report"]["raw_alerts"], 40)
        self.assertEqual(payload["report"]["decision"], "human")
        self.assertFalse(
            [row for row in payload["report"]["trace"] if row["verdict"] == "error"],
            "线程内不应因信号限制而判 error",
        )

    def test_policy_agents_have_owners(self):
        data = service.policy()
        self.assertTrue(all(agent["owner"] != "未登记" for agent in data["agents"]))


if __name__ == "__main__":
    unittest.main()
