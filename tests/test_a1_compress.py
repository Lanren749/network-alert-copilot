"""A1 告警压缩单测：六条规则逐条覆盖 + 配置化 + 不丢告警。

组长自测用：改坏任一规则、丢一张卡、配置不生效，这里都会红。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.a1_compress import agent as a1  # noqa: E402
from src.contracts import Alert, AlertBatch  # noqa: E402


def _alert(aid: str, ne: str = "gNB-1", code: str = "W-A", ts: str = "2026-12-24T09:00:00+08:00", **kw) -> Alert:
    return Alert(
        alert_id=aid,
        ne=ne,
        domain=kw.pop("domain", "wireless"),
        alarm_code=code,
        title=kw.pop("title", code),
        severity=kw.pop("severity", "major"),
        raised_at=ts,
        **kw,
    )


def _run(alerts: list[Alert], params: dict | None = None):
    batch = AlertBatch(batch_id="T", window_start="", window_end="", alerts=alerts)
    return a1.run(batch, params)


def _full_batch() -> AlertBatch:
    raw = json.loads((ROOT / "data" / "alerts" / "batch-001.json").read_text(encoding="utf-8"))
    from src.contracts import parse_batch

    return parse_batch(raw)


class TestRules(unittest.TestCase):
    def test_r1_duplicate_merged(self):
        result = _run([
            _alert("A1", code="W-X", ts="2026-12-24T09:00:00+08:00"),
            _alert("A2", code="W-X", ts="2026-12-24T09:00:30+08:00"),
        ])
        events = result.data["events"]
        self.assertEqual(len(events), 1)
        self.assertIn("R1", events[0]["rules"])
        self.assertEqual(events[0]["duplicate_count"], 1)

    def test_r2_nearby_same_ne_merged(self):
        result = _run([
            _alert("B1", code="W-X", ts="2026-12-24T09:00:00+08:00"),
            _alert("B2", code="W-Y", ts="2026-12-24T09:01:00+08:00"),
        ])
        events = result.data["events"]
        self.assertEqual(len(events), 1)
        self.assertIn("R2", events[0]["rules"])

    def test_r3_link_ends_merged(self):
        result = _run([
            _alert("C1", ne="OTN-1", domain="transport", code="T-LOS", link_id="LNK-1", role="primary"),
            _alert("C2", ne="OTN-2", domain="transport", code="T-LOS", link_id="LNK-1", role="backup"),
        ])
        events = result.data["events"]
        self.assertEqual(len(events), 1)
        self.assertIn("R3", events[0]["rules"])
        self.assertIn("R4", events[0]["rules"])
        self.assertEqual(events[0]["alert_ids"], ["C1", "C2"])

    def test_r4_primary_kept_as_head(self):
        result = _run([
            _alert("D1", ne="OTN-2", domain="transport", code="T-P", link_id="LNK-2", role="backup",
                   ts="2026-12-24T09:00:05+08:00"),
            _alert("D2", ne="OTN-1", domain="transport", code="T-P", link_id="LNK-2", role="primary",
                   ts="2026-12-24T09:00:10+08:00"),
        ])
        self.assertIn("R4", result.data["events"][0]["rules"])

    def test_r5_storm_within_window(self):
        alerts = [_alert(f"E{i}", code=f"W-{i}", ts=f"2026-12-24T09:00:{i * 10:02d}+08:00") for i in range(5)]
        result = _run(alerts)
        events = result.data["events"]
        self.assertEqual(len(events), 1)
        self.assertIn("R5", events[0]["rules"])
        self.assertTrue(events[0]["storm"])
        self.assertEqual(result.data["stats"]["storm_events"], 1)

    def test_r5_not_triggered_below_threshold(self):
        alerts = [_alert(f"F{i}", code=f"W-{i}", ts=f"2026-12-24T09:00:{i * 10:02d}+08:00") for i in range(4)]
        result = _run(alerts)
        self.assertNotIn("R5", result.data["events"][0]["rules"])
        self.assertFalse(result.data["events"][0]["storm"])

    def test_r6_parent_child_mixed_event(self):
        result = _run([
            _alert("G1", ne="OTN-9", domain="transport", code="T-FLAP", ts="2026-12-24T09:00:00+08:00"),
            _alert("G2", ne="gNB-9", code="W-OOS", ts="2026-12-24T09:00:25+08:00", parent_ne="OTN-9"),
        ])
        events = result.data["events"]
        self.assertEqual(len(events), 1)
        self.assertIn("R6", events[0]["rules"])
        self.assertEqual(events[0]["domain"], "mixed")

    def test_r6_kpi_strong_correlation(self):
        result = _run([
            _alert("H1", ne="OTN-9", domain="transport", code="T-POW", ts="2026-12-24T09:00:00+08:00",
                   kpi={"rx_power_dbm": -18.2}),
            _alert("H2", ne="gNB-9", code="W-POW", ts="2026-12-24T09:00:20+08:00", parent_ne="OTN-9",
                   kpi={"rx_power_dbm": -18.0}),
        ])
        self.assertEqual(result.data["events"][0]["kpi_correlation"], "strong")

    def test_r6_kpi_weak_when_no_shared_key(self):
        result = _run([
            _alert("I1", ne="OTN-9", domain="transport", code="T-POW", ts="2026-12-24T09:00:00+08:00",
                   kpi={"flap_times": 9}),
            _alert("I2", ne="gNB-9", code="W-OOS", ts="2026-12-24T09:00:20+08:00", parent_ne="OTN-9",
                   kpi={"active_users": 0}),
        ])
        self.assertEqual(result.data["events"][0]["kpi_correlation"], "weak")

    def test_r0_unmatched_kept(self):
        result = _run([_alert("J1", code="W-LONELY")])
        event = result.data["events"][0]
        self.assertEqual(event["rules"], ["R0-未命中"])
        self.assertTrue(event["unmatched"])
        self.assertEqual(result.data["stats"]["unmatched_kept"], 1)

    def test_different_ne_never_merged(self):
        result = _run([
            _alert("K1", ne="gNB-1", code="W-X", ts="2026-12-24T09:00:00+08:00"),
            _alert("K2", ne="gNB-2", code="W-X", ts="2026-12-24T09:00:10+08:00"),
        ])
        self.assertEqual(len(result.data["events"]), 2)


class TestBatchAndConfig(unittest.TestCase):
    def test_full_batch_keeps_every_alert(self):
        batch = _full_batch()
        result = a1.run(batch)
        kept = sum(len(event["alert_ids"]) for event in result.data["events"])
        self.assertEqual(kept, 40)
        self.assertLess(result.data["stats"]["events"], 40)

    def test_empty_batch_returns_unknown(self):
        result = _run([])
        self.assertEqual(result.verdict, "unknown")
        self.assertTrue(result.requires_human)

    def test_params_loaded_from_file(self):
        params = a1.load_params()
        self.assertEqual(params["R1"]["window_s"], 600)
        self.assertEqual(params["R5"]["min_alerts"], 5)

    def test_params_override_from_file(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump({"params": {"R5": {"min_alerts": 3}}}, handle)
            path = handle.name
        params = a1.load_params(path)
        Path(path).unlink()
        self.assertEqual(params["R5"]["min_alerts"], 3)
        self.assertEqual(params["R1"]["window_s"], 600)  # 未覆盖的沿用默认值

    def test_config_override_changes_behaviour(self):
        alerts = [_alert(f"L{i}", code=f"W-{i}", ts=f"2026-12-24T09:00:{i * 10:02d}+08:00") for i in range(3)]
        params = a1.load_params()
        params["R5"]["min_alerts"] = 3
        result = _run(alerts, params)
        self.assertIn("R5", result.data["events"][0]["rules"])

    def test_missing_config_falls_back(self):
        params = a1.load_params("/tmp/definitely-missing-rules.json")
        self.assertEqual(params["R2"]["window_s"], 300)


if __name__ == "__main__":
    unittest.main()
