"""A6 tests use synthetic IDs and only the public read-only interface."""
from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from src.contracts import Alert, AlertBatch, parse_batch, validate_result
from src.agents.a6_review.agent import run
from src.orchestration.hierarchical_flow import run_batch

ROOT = Path(__file__).resolve().parents[1]
T0 = "2026-12-24T09:00:00+08:00"


def fixture() -> AlertBatch:
    # Topology node read from the shared synthetic topology, not a real device.
    topology = json.loads((ROOT / "data" / "topology.json").read_text())
    node = topology["parent_child"][0]["child"]
    alerts = [Alert("SYN-01", node, "wireless", "TEST", "synthetic", "major", T0),
              Alert("SYN-02", node, "wireless", "TEST", "synthetic", "major",
                    "2026-12-24T09:00:30+08:00")]
    event = {"event_id": "EVT-SYN", "domain": "wireless", "alert_ids": ["SYN-01", "SYN-02"],
             "judgements": [{"agent": "a2_wireless", "verdict": "ok", "conclusion": "已记录现象"}]}
    trace = [
        {"agent": "a1_compress", "scope": "batch", "verdict": "ok",
         "latency_ms": 1, "finished_at": "2026-12-24T09:01:00+08:00"},
        {"agent": "a2_wireless", "scope": "EVT-SYN", "verdict": "ok",
         "latency_ms": 1, "finished_at": "2026-12-24T09:01:10+08:00"},
        {"agent": "a4_rootcause", "scope": "batch", "verdict": "ok",
         "latency_ms": 1, "finished_at": "2026-12-24T09:02:00+08:00"},
        {"agent": "a5_notice", "scope": "batch", "verdict": "ok",
         "latency_ms": 1, "finished_at": "2026-12-24T09:05:00+08:00"},
    ]
    return AlertBatch("SYN", T0, "2026-12-24T10:00:00+08:00", alerts, {
        "a1_compress": {"stats": {"raw": 2, "events": 1}, "events": [copy.deepcopy(event)]},
        "events": [event],
        "a4_rootcause": {"groups": [], "conflicts": []},
        "a5_notice": {"level": "P1", "draft": "模拟通告", "sla_minutes": 5},
        "trace": trace,
    })


class TestA6Review(unittest.TestCase):
    def test_valid_contract_and_clean_review(self):
        r = run(fixture())
        self.assertEqual(validate_result(r), [])
        self.assertEqual(set(r.data), {"compression_ratio", "timeline", "sla_breaches", "gaps", "verdict_note"})
        self.assertEqual(r.verdict, "ok")
        self.assertEqual(r.data["gaps"], [])

    def test_ratio_is_cards_over_alerts(self):
        b = fixture()
        self.assertEqual(run(b).data["compression_ratio"], 0.5)
        b.alerts.append(copy.deepcopy(b.alerts[0]))
        b.alerts[-1].alert_id = "SYN-03"
        for event in [b.upstream["events"][0], b.upstream["a1_compress"]["events"][0]]:
            event["alert_ids"].append("SYN-03")
        b.upstream["a1_compress"]["stats"]["raw"] = 3
        self.assertEqual(run(b).data["compression_ratio"], 0.33)

    def test_empty_batch_null(self):
        r = run(AlertBatch("EMPTY", "", ""))
        self.assertIsNone(r.data["compression_ratio"])
        self.assertTrue(any("数据不全" in x for x in r.data["gaps"]))
        self.assertTrue(r.requires_human)

    def test_count_mismatch(self):
        b = fixture()
        b.upstream["a1_compress"]["stats"]["raw"] = 3
        self.assertIsNone(run(b).data["compression_ratio"])

    def test_duplicate_or_lost_member(self):
        b = fixture()
        b.upstream["events"][0]["alert_ids"] = ["SYN-01", "SYN-01"]
        r = run(b)
        self.assertIsNone(r.data["compression_ratio"])
        self.assertTrue(any("遗漏" in x for x in r.data["gaps"]))

    def test_missing_trace_has_no_fake_time(self):
        b = fixture()
        b.upstream.pop("trace")
        r = run(b).data
        self.assertTrue(any("轨迹缺失" in x for x in r["gaps"]))
        self.assertIn("无法判定", r["verdict_note"])
        self.assertIsNone(next(x["at"] for x in r["timeline"] if x["by"] == "a5_notice"))

    def test_missing_domain_conclusion(self):
        b = fixture()
        b.upstream["events"][0]["judgements"][0]["conclusion"] = None
        r = run(b).data
        self.assertEqual(r["compression_ratio"], 0.5)
        self.assertTrue(any("域结论缺失" in x for x in r["gaps"]))

    def test_degraded_domain_is_logged(self):
        b = fixture()
        b.upstream["events"][0]["judgements"][0]["verdict"] = "degraded"
        self.assertTrue(any("degraded" in x for x in run(b).data["gaps"]))

    def test_error_trace_is_logged(self):
        b = fixture()
        b.upstream["trace"][1]["verdict"] = "error"
        self.assertTrue(any("error" in x for x in run(b).data["gaps"]))

    def test_missing_topology(self):
        b = fixture()
        b.alerts[0].ne = "SYNTHETIC-MISSING"
        self.assertTrue(any("拓扑缺口" in x and "SYN-01" in x for x in run(b).data["gaps"]))

    def test_missing_domain_trace(self):
        b = fixture()
        b.upstream["trace"].pop(1)
        self.assertTrue(any("缺 a2_wireless" in x for x in run(b).data["gaps"]))

    def test_timeline_nodes_and_order(self):
        b = fixture()
        b.alerts.reverse()
        rows = run(b).data["timeline"]
        self.assertEqual(rows[0]["at"], T0)
        self.assertTrue(all(set(row) == {"at", "what", "by"} for row in rows))
        self.assertTrue(any(x["by"] == "a4_rootcause" and "跨域并组" in x["what"] for x in rows))
        self.assertTrue(any(x["by"] == "a5_notice" and "定级" in x["what"] for x in rows))

    def test_sla_boundary_is_pass(self):
        r = run(fixture()).data
        self.assertIn("实测 300 秒，达标", r["verdict_note"])
        self.assertEqual(r["sla_breaches"], [])

    def test_sla_breach_and_human(self):
        b = fixture()
        b.upstream["trace"][-1]["finished_at"] = "2026-12-24T09:05:01+08:00"
        r = run(b)
        self.assertEqual(r.data["sla_breaches"][0]["elapsed_seconds"], 301)
        self.assertIn("未达标", r.data["verdict_note"])
        self.assertTrue(r.requires_human)

    def test_all_three_sla_levels(self):
        for level, minutes in (("P1", 5), ("P2", 15), ("P3", 240)):
            with self.subTest(level=level):
                b = fixture()
                b.upstream["a5_notice"].update(level=level, sla_minutes=minutes)
                self.assertIn(f"{level} SLA {minutes} 分钟", run(b).data["verdict_note"])

    def test_elapsed_is_timezone_aware(self):
        b = fixture()
        b.upstream["trace"][-1]["finished_at"] = "2026-12-24T01:05:00Z"
        self.assertIn("实测 300 秒，达标", run(b).data["verdict_note"])

    def test_missing_or_bad_sla_time(self):
        for bad in (None, "2026-12-24T09:02:00", "invalid", "2026-12-24T08:59:59+08:00"):
            with self.subTest(value=bad):
                b = fixture()
                b.upstream["trace"][-1]["finished_at"] = bad
                r = run(b).data
                self.assertIn("无法判定", r["verdict_note"])
                self.assertFalse(r["sla_breaches"])

    def test_sla_policy_mismatch(self):
        b = fixture()
        b.upstream["a5_notice"]["sla_minutes"] = 10
        self.assertIn("门限冲突", run(b).data["verdict_note"])

    def test_draft_timestamp_preferred_and_conflict(self):
        b = fixture()
        b.upstream["a5_notice"]["draft_generated_at"] = "2026-12-24T09:04:00+08:00"
        self.assertIn("240 秒，达标", run(b).data["verdict_note"])
        b.upstream["a5_notice"]["generated_at"] = "2026-12-24T09:06:00+08:00"
        self.assertIn("无法判定", run(b).data["verdict_note"])

    def test_missing_raw_alarm_time_cannot_claim_pass(self):
        b = fixture()
        b.alerts[1].raised_at = ""
        self.assertIn("无法判定", run(b).data["verdict_note"])

    def test_no_draft_no_sla(self):
        b = fixture()
        b.upstream["a5_notice"]["draft"] = None
        self.assertIn("无法判定", run(b).data["verdict_note"])

    def test_malformed_input_degrades_not_raises(self):
        b = fixture()
        b.upstream["events"] = [None]
        b.upstream["trace"] = [{"agent": []}]
        r = run(b)
        self.assertEqual(r.verdict, "degraded")
        self.assertIsNone(r.data["compression_ratio"])

    def test_read_only_and_no_blame(self):
        b = fixture()
        before = copy.deepcopy(b)
        r = run(b)
        self.assertEqual(b, before)
        self.assertNotIn("操作失误", json.dumps(r.to_dict(), ensure_ascii=False))

    def test_real_pipeline_ratio_and_unknown_sla(self):
        batch = parse_batch(json.loads((ROOT / "data/alerts/batch-001.json").read_text()))
        r = run_batch(batch)
        review = r["review"]
        self.assertEqual(review["compression_ratio"], round(r["event_count"] / r["raw_alerts"], 2))
        self.assertEqual(review["compression_ratio"], 0.55)
        self.assertTrue(review["gaps"])
        self.assertTrue(any(x["by"] == "a4_rootcause" for x in review["timeline"]))
        self.assertTrue(any(x["by"] == "a5_notice" for x in review["timeline"]))
        self.assertEqual(r["action_gate"], "human")


if __name__ == "__main__":
    unittest.main()
