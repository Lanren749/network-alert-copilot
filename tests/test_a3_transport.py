"""A3 传输域研判单测 —— 方帝斯（F25011202 / fangdisi070903-boop）

覆盖任务书里的 4 个失败模式 + 链路两端合并 + 保护倒换不降级，共 15 条。
运行：python3 -m unittest tests.test_a3_transport -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.a3_transport import agent as a3  # noqa: E402
from src.contracts import Alert, AlertBatch, parse_batch, validate_result  # noqa: E402


def _alert(alert_id: str, ne: str, code: str, *, domain: str = "transport", severity: str = "major",
           link_id: str | None = None, role: str | None = None, parent_ne: str | None = None,
           kpi: dict | None = None, title: str = "") -> Alert:
    return Alert(
        alert_id=alert_id,
        ne=ne,
        domain=domain,
        alarm_code=code,
        title=title,
        severity=severity,
        raised_at="2026-12-24T09:00:00+08:00",
        link_id=link_id,
        role=role,
        parent_ne=parent_ne,
        kpi=dict(kpi or {}),
    )


def _batch(alerts: list[Alert], event_ids: list[str] | None = None, domain: str = "transport") -> AlertBatch:
    event = {
        "event_id": "EVT-TEST",
        "ne": alerts[0].ne if alerts else "multi",
        "domain": domain,
        "severity": alerts[0].severity if alerts else "warning",
        "alert_ids": event_ids if event_ids is not None else [a.alert_id for a in alerts],
    }
    return AlertBatch(
        batch_id="BATCH-TEST",
        window_start="2026-12-24T09:00:00+08:00",
        window_end="2026-12-24T10:15:00+08:00",
        alerts=alerts,
        upstream={"event": event},
    )


def _real_batch() -> AlertBatch:
    raw = json.loads((ROOT / "data" / "alerts" / "batch-001.json").read_text(encoding="utf-8"))
    return parse_batch(raw)


def _run_on_event(batch: AlertBatch, event_id: str):
    event = next(e for e in batch.upstream.get("events", []) if e["event_id"] == event_id)
    return a3.run(batch.with_upstream(event=event))


class TestLinkEvent(unittest.TestCase):
    """链路事件：两端同码只出一条结论，且带光功率依据。"""

    def setUp(self):
        base = _real_batch()
        compressed = __import__("src.agents.a1_compress.agent", fromlist=["run"]).run(base)
        self.batch = base.with_upstream(a1_compress=compressed.data, events=compressed.data["events"])
        self.result = _run_on_event(self.batch, "EVT-02")

    def test_link_event_has_single_conclusion(self):
        self.assertEqual(self.result.verdict, "ok")
        self.assertTrue(any("只出一条结论" in b for b in self.result.data["basis"]), self.result.data["basis"])
        self.assertEqual(self.result.data["link_id"], "LNK-771")

    def test_link_event_basis_contains_rx_power(self):
        self.assertTrue(any("收光功率" in b for b in self.result.data["basis"]), self.result.data["basis"])
        self.assertIn("-18.4", json.dumps(self.result.data, ensure_ascii=False))

    def test_link_event_not_degraded_when_one_end_provides_metric(self):
        # LOS 自身没有 kpi，但同事件的光功率告警补齐了指标，不应判 degraded
        self.assertNotEqual(self.result.verdict, "degraded")
        self.assertEqual(self.result.data["needs_collect"], [])


class TestFailureModes(unittest.TestCase):
    """任务书点名的四种失败模式。"""

    def test_los_only_without_rx_power_degrades(self):
        batch = _batch([_alert("ALM-X1", "OTN-9001", "T-LOS", severity="critical", link_id="LNK-900")])
        result = a3.run(batch)
        self.assertEqual(result.verdict, "degraded")
        self.assertIn("rx_power_dbm", result.data["needs_collect"])
        self.assertTrue(result.requires_human)

    def test_ber_high_without_ber_value_degrades(self):
        batch = _batch([_alert("ALM-X2", "OTN-9002", "T-BER-HIGH", link_id="LNK-901")])
        result = a3.run(batch)
        self.assertEqual(result.verdict, "degraded")
        self.assertIn("ber", result.data["needs_collect"])

    def test_protection_switch_success_does_not_downgrade(self):
        batch = _batch([
            _alert("ALM-X3", "OTN-9003", "T-OTDR-DEGRADE", severity="major", link_id="LNK-902",
                   role="primary", kpi={"rx_power_dbm": -18.4}),
            _alert("ALM-X4", "OTN-9004", "T-PROT-SWITCH", severity="warning", link_id="LNK-902",
                   role="backup", kpi={"switch_times": 2}),
        ])
        result = a3.run(batch)
        self.assertEqual(result.verdict, "ok")
        self.assertNotEqual(result.data["severity_hint"], "warning")
        self.assertEqual(result.data["severity_hint"], "critical")
        self.assertTrue(any("不降低等级" in b for b in result.data["basis"]), result.data["basis"])

    def test_mixed_event_reports_suspect_without_cross_domain_claim(self):
        batch = _batch([
            _alert("ALM-X5", "OTN-3401", "T-LINK-FLAP", link_id="LNK-812", kpi={"flap_times": 9}),
            _alert("ALM-X6", "gNB-0402", "W-CELL-OOS", domain="wireless", severity="critical",
                   parent_ne="OTN-3401"),
        ], domain="mixed")
        result = a3.run(batch)
        self.assertEqual(result.verdict, "conflict")
        self.assertEqual(result.data["cross_domain_hint"], "gNB-0402")
        self.assertTrue(result.requires_human)
        self.assertIn("不断言因果", result.data["conclusion"])
        self.assertNotIn("gNB-0402 导致", result.data["conclusion"])

    def test_duplicate_alerts_are_counted_once(self):
        batch = _batch([
            _alert("ALM-X7", "OTN-9005", "T-BER-HIGH", link_id="LNK-903", kpi={"ber": 2e-06}),
            _alert("ALM-X8", "OTN-9005", "T-BER-HIGH", link_id="LNK-903", kpi={"ber": 2e-06}),
        ])
        result = a3.run(batch)
        self.assertTrue(any("重复上报" in b for b in result.data["basis"]), result.data["basis"])
        self.assertEqual(result.data["conclusion"].count("误码率越限"), 1)


class TestThresholds(unittest.TestCase):
    """门限判定：光功率、误码、闪断。"""

    def test_rx_power_severity_bands(self):
        severe = a3.run(_batch([_alert("ALM-Y1", "OTN-9101", "T-OTDR-DEGRADE", kpi={"rx_power_dbm": -18.2})]))
        self.assertEqual(severe.data["severity_hint"], "critical")

        major = a3.run(_batch([_alert("ALM-Y2", "OTN-9102", "T-OTDR-MINOR", severity="warning",
                                       kpi={"rx_power_dbm": -15.1})]))
        self.assertEqual(major.data["severity_hint"], "major")

        normal = a3.run(_batch([_alert("ALM-Y3", "OTN-9103", "T-OTDR-MINOR", severity="warning",
                                       kpi={"rx_power_dbm": -14.0})]))
        self.assertEqual(normal.data["severity_hint"], "warning")

    def test_ber_threshold(self):
        result = a3.run(_batch([_alert("ALM-Y4", "OTN-9104", "T-BER-HIGH", kpi={"ber": 1.2e-06})]))
        self.assertEqual(result.data["severity_hint"], "major")
        self.assertIn("误码率", result.data["conclusion"])

        severe = a3.run(_batch([_alert("ALM-Y5", "OTN-9105", "T-BER-HIGH", kpi={"ber": 2e-05})]))
        self.assertEqual(severe.data["severity_hint"], "critical")

    def test_flap_threshold(self):
        result = a3.run(_batch([_alert("ALM-Y6", "OTN-9106", "T-LINK-FLAP", kpi={"flap_times": 9})]))
        self.assertEqual(result.data["severity_hint"], "major")
        self.assertIn("9 次", result.data["conclusion"])


class TestBoundaries(unittest.TestCase):
    """边界：设备告警不误降级、无传输告警兜底、只读不出口处置动作。"""

    def test_equipment_alarm_not_degraded(self):
        result = a3.run(_batch([_alert("ALM-Z1", "OTN-9201", "T-FAN-FAIL", severity="major",
                                       kpi={"fan_rpm": 0})]))
        self.assertEqual(result.verdict, "ok")
        self.assertEqual(result.data["needs_collect"], [])
        self.assertIn("设备与同步类告警", result.data["conclusion"])

    def test_no_transport_alarm_returns_unknown(self):
        batch = _batch([_alert("ALM-Z2", "gNB-0505", "W-CELL-OOS", domain="wireless")], domain="wireless")
        result = a3.run(batch)
        self.assertEqual(result.verdict, "unknown")
        self.assertIsNone(result.data["conclusion"])
        self.assertTrue(result.requires_human)

    def test_read_only_no_action_generated(self):
        batch = _batch([_alert("ALM-Z3", "OTN-9203", "T-LOS", severity="critical", link_id="LNK-930",
                               kpi={"rx_power_dbm": -19.5})])
        result = a3.run(batch)
        text = result.data["conclusion"] + "".join(result.data["basis"])
        for verb in ("重启", "断网", "割接", "下发", "自动倒换"):
            self.assertNotIn(verb, text)

    def test_result_passes_contract(self):
        result = a3.run(_batch([_alert("ALM-Z4", "OTN-9204", "T-LINK-FLAP", kpi={"flap_times": 6})]))
        self.assertEqual(validate_result(result), [])
        self.assertTrue(0.0 <= result.confidence <= 1.0)


class TestAssets(unittest.TestCase):
    """交付物自检：门限表与自造样本。"""

    def test_thresholds_file_shape(self):
        data = json.loads((ROOT / "data" / "transport_thresholds.json").read_text(encoding="utf-8"))
        for key in ("rx_power_dbm", "ber", "switch_times", "flap_times"):
            self.assertIn(key, data["metrics"])
        for code in ("T-LOS", "T-OTDR-DEGRADE", "T-BER-HIGH", "T-PROT-SWITCH", "T-LINK-FLAP"):
            self.assertIn(code, data["codes"])

    def test_extra_samples_shape(self):
        raw = json.loads((ROOT / "data" / "alerts" / "extra" / "a3_transport.json").read_text(encoding="utf-8"))
        transport = [a for a in raw["alerts"] if a["domain"] == "transport"]
        self.assertEqual(len(transport), 5)
        self.assertTrue(any(not a.get("kpi", {}).get("rx_power_dbm") and a["alarm_code"] == "T-LOS"
                            for a in transport), "应含 1 条缺光功率样本")
        self.assertTrue(any(a["domain"] == "wireless" and a.get("parent_ne") for a in raw["alerts"]),
                        "应含 1 条跨域嫌疑样本")


if __name__ == "__main__":
    unittest.main()
