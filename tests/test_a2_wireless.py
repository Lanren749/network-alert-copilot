"""A2 无线域研判 Agent 单测（负责人：刘俊良 F25011528）。

覆盖任务书要求的 4 条失败模式 + 各告警码正例/反例 + 契约校验。
运行：python -m unittest tests.test_a2_wireless -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.a2_wireless import agent as a2  # noqa: E402
from src.contracts import Alert, AlertBatch, validate_result  # noqa: E402


def _alert(aid: str, code: str, kpi: dict, ne: str = "gNB-T", domain: str = "wireless", **kw) -> Alert:
    return Alert(
        alert_id=aid,
        ne=ne,
        domain=domain,
        alarm_code=code,
        title=kw.get("title", code),
        severity=kw.get("severity", "major"),
        raised_at=kw.get("raised_at", "2026-12-24T12:00:00+08:00"),
        kpi=kpi,
        text=kw.get("text", ""),
        parent_ne=kw.get("parent_ne"),
    )


def _run(alerts: list[Alert], domain: str = "wireless"):
    event = {
        "event_id": "EVT-T",
        "ne": alerts[0].ne if alerts else "multi",
        "domain": domain,
        "alert_ids": [a.alert_id for a in alerts],
    }
    batch = AlertBatch(batch_id="T", window_start="", window_end="", alerts=list(alerts), upstream={"event": event})
    return a2.run(batch)


class TestAlarmCodePositives(unittest.TestCase):
    """各告警码正例：指标越限 → ok + 无线侧结论 + 可复核 basis。"""

    def test_vswr_alarm_positive(self):
        res = _run([_alert("T-1", "W-RRU-VSWR", {"vswr": 3.4})])
        self.assertEqual(res.verdict, "ok")
        self.assertGreater(res.confidence, 0.6)
        joined = " ".join(res.data["basis"])
        self.assertIn("vswr 3.4 > 2.5", joined)
        self.assertIn("无线侧", res.data["conclusion"])

    def test_tx_power_dev_alarm(self):
        res = _run([_alert("T-2", "W-TX-POWER", {"tx_power_dbm": -12})])
        self.assertEqual(res.verdict, "ok")
        joined = " ".join(res.data["basis"])
        self.assertIn("tx_power_dev_db 6 > 3", joined)

    def test_cell_oos_positive(self):
        res = _run([_alert("T-3", "W-CELL-OOS", {"active_users": 0}, severity="critical")])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("active_users 0 ≤ 0", " ".join(res.data["basis"]))
        self.assertIn("active_users=0", res.data["conclusion"])

    def test_rru_temp_alarm(self):
        res = _run([_alert("T-4", "W-RRU-TEMP", {"temp_c": 78})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("rru_temp_c 78 > 75", " ".join(res.data["basis"]))

    def test_gps_sync_alarm(self):
        res = _run([_alert("T-5", "W-GPS-ANTENNA", {"satellites": 2})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("gps_satellites 2 < 4", " ".join(res.data["basis"]))


class TestAlarmCodeNegatives(unittest.TestCase):
    """反例：指标未越限 → 不得硬归因无线侧。"""

    def test_vswr_normal_negative(self):
        res = _run([_alert("T-6", "W-RRU-VSWR", {"vswr": 1.2})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("vswr 1.2 未越门限", " ".join(res.data["basis"]))
        self.assertIn("不一致", " ".join(res.data["notes"]))
        self.assertLess(res.confidence, 0.5)

    def test_tx_power_warning_only(self):
        res = _run([_alert("T-7", "W-TX-POWER-MINOR", {"tx_power_dbm": -9})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("tx_power_dev_db 3 > 2", " ".join(res.data["basis"]))
        self.assertIn("疑似无线侧", res.data["conclusion"])
        self.assertLess(res.confidence, 0.65)

    def test_cell_oos_negative(self):
        res = _run([_alert("T-8", "W-CELL-OOS", {"active_users": 12})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("active_users 12 未越门限", " ".join(res.data["basis"]))

    def test_temp_mismatch_low_confidence(self):
        res = _run([_alert("T-9", "W-BTS-TEMP-HIGH", {"temp_c": 58})])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("未越门限", " ".join(res.data["basis"]))
        self.assertLess(res.confidence, 0.5)


class TestFailureModes(unittest.TestCase):
    """任务书 4 条失败模式。"""

    def test_missing_kpi_degraded(self):
        res = _run([_alert("F-1", "W-CLOCK-DEGRADE", {})])
        self.assertEqual(res.verdict, "degraded")
        self.assertTrue(res.data["needs_collect"])
        self.assertIn("clock_offset_us", " ".join(res.data["needs_collect"]))
        self.assertIn("不予猜测", res.data["conclusion"])

    def test_mixed_event_conflict_only_wireless(self):
        alerts = [
            _alert("F-2a", "W-CELL-OOS", {"active_users": 0}, ne="gNB-7712", text="基站回传中断，疑似受上游影响", parent_ne="OTN-3401"),
            _alert("F-2b", "T-LINK-FLAP", {"flap_times": 7}, ne="OTN-3401", domain="transport"),
        ]
        res = _run(alerts, domain="mixed")
        self.assertEqual(res.verdict, "conflict")
        self.assertIn("仅无线侧", res.data["conclusion"])
        self.assertTrue(res.data["cross_domain_hint"])
        self.assertEqual(res.handoff, "a4_rootcause")

    def test_duplicates_not_double_counted(self):
        alerts = [
            _alert("F-3a", "W-RRU-VSWR", {"vswr": 2.8}),
            _alert("F-3b", "W-RRU-VSWR", {"vswr": 3.1}),
            _alert("F-3c", "W-RRU-VSWR", {"vswr": 3.4}),
        ]
        res = _run(alerts)
        vswr_rows = [b for b in res.data["basis"] if b.startswith("vswr")]
        self.assertEqual(len(vswr_rows), 1)
        self.assertIn("3.4", vswr_rows[0])
        self.assertIn("取最大值", vswr_rows[0])

    def test_core_alert_mixed_in(self):
        alerts = [
            _alert("F-4a", "W-CELL-OOS", {"active_users": 0}),
            _alert("F-4b", "C-MME-LOAD-HIGH", {"cpu": 88}, ne="CORE-MME-01", domain="core"),
        ]
        res = _run(alerts, domain="mixed")
        notes = " ".join(res.data["notes"])
        self.assertIn("核心网告警", notes)
        self.assertIn("不在本域范围", notes)

    def test_unknown_code_degraded(self):
        res = _run([_alert("F-5", "W-XYZ-FOO", {})])
        self.assertEqual(res.verdict, "degraded")
        self.assertIn("W-XYZ-FOO", " ".join(res.data["needs_collect"]))


class TestSpecialCases(unittest.TestCase):
    def test_energy_save_is_benign(self):
        res = _run([_alert("S-1", "W-ENERGY-SAVE", {}, severity="warning", text="低话务时段正常行为")])
        self.assertEqual(res.verdict, "ok")
        self.assertIn("正常行为", res.data["conclusion"])

    def test_no_wireless_alerts_unknown(self):
        alerts = [_alert("S-2", "T-LOS", {}, ne="OTN-1", domain="transport")]
        res = _run(alerts, domain="transport")
        self.assertEqual(res.verdict, "unknown")

    def test_extra_samples_all_runnable(self):
        raw = json.loads((ROOT / "data" / "alerts" / "extra" / "a2_wireless.json").read_text(encoding="utf-8"))
        alerts = {a["alert_id"]: a for a in raw["alerts"]}
        cases = {
            "A2X-001": "ok",
            "A2X-002": "degraded",
            "A2X-004": "ok",
            "A2X-005": "ok",
        }
        for aid, expected in cases.items():
            a = alerts[aid]
            res = _run([_alert(a["alert_id"], a["alarm_code"], a.get("kpi", {}), ne=a["ne"], text=a.get("text", ""))])
            self.assertEqual(res.verdict, expected, f"{aid}: {res.data['conclusion']}")

        # mixed 组合：A2X-003（无线退服）+ A2X-006（传输闪断）
        mixed = [
            _alert("A2X-003", "W-CELL-OOS", {"active_users": 0}, ne="gNB-7712", text="基站回传中断，疑似受上游影响", parent_ne="OTN-7799"),
            _alert("A2X-006", "T-LINK-FLAP", {"flap_times": 7}, ne="OTN-7799", domain="transport"),
        ]
        res = _run(mixed, domain="mixed")
        self.assertEqual(res.verdict, "conflict")
        self.assertIn("仅无线侧", res.data["conclusion"])


class TestContract(unittest.TestCase):
    def test_result_passes_contract_validation(self):
        res = _run([_alert("C-1", "W-RRU-VSWR", {"vswr": 2.9})])
        self.assertEqual(validate_result(res), [])

    def test_data_has_required_keys(self):
        res = _run([_alert("C-2", "W-CELL-OOS", {"active_users": 0})])
        for key in ("domain", "conclusion", "basis", "needs_collect", "cross_domain_hint"):
            self.assertIn(key, res.data)

    def test_conclusion_always_scoped(self):
        for code, kpi in [("W-RRU-VSWR", {"vswr": 3.4}), ("W-CLOCK-DEGRADE", {}), ("W-ENERGY-SAVE", {})]:
            res = _run([_alert("C-3", code, kpi)])
            self.assertIn("仅无线侧", res.data["conclusion"], f"{code} 结论缺少作用域标注")


class TestRegressionCrossDomainOnlyCode(unittest.TestCase):
    """回归用例（组长合并后补）：纯跨域告警码没有本域指标时不得抛 KeyError。"""

    def test_battery_low_does_not_crash(self):
        res = _run([_alert("R-1", "W-BATTERY-LOW", {"soc": 22})])
        self.assertIsNone(res.error)
        self.assertIn(res.verdict, ("ok", "degraded", "conflict"))
        self.assertFalse(any("soc" in item for item in res.data["needs_collect"]))


if __name__ == "__main__":
    unittest.main()
