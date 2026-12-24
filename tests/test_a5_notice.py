"""A5 定级、事实边界、模板拦截与编排交接。"""

import json
import signal
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from src.agents.a5_notice import agent
from src.contracts import AlertBatch, parse_batch, validate_result

DATA = Path(__file__).resolve().parents[1] / "data"


def event(severity="major", **extra):
    return {"event_id": "EVT-01", "severity": severity, "ne": "gNB-0217",
            "raised_at": "2026-12-24T09:00:12+08:00", "titles": ["射频单元驻波比越限"],
            **extra}


def batch(*events, **root):
    return AlertBatch("A5", "", "").with_upstream(
        events=list(events), a4_rootcause={"conflicts": [], "groups": [], **root})


def sample():
    return parse_batch(json.loads((DATA / "alerts/batch-001.json").read_text(encoding="utf-8")))


class TestNotice(unittest.TestCase):
    def check_level(self, b, level, minutes):
        result = agent.run(b)
        self.assertEqual(validate_result(result), [])
        self.assertEqual(result.verdict, "ok", result.error)
        self.assertFalse(result.requires_human)
        data = result.data
        self.assertEqual(set(data), {"level", "sla_minutes", "path", "notify", "draft",
                                     "draft_generated_at", "pending_confirmation"})
        self.assertEqual((data["level"], data["sla_minutes"]), (level, minutes))
        config = json.loads((DATA / "escalation.json").read_text(encoding="utf-8"))
        policy = next(row for row in config["levels"] if row["level"] == level)
        for field in ("notify", "path", "sla_minutes"):
            self.assertEqual(data[field], policy[field])
        draft = data["draft"]
        self.assertIn(level, draft)
        self.assertTrue(120 <= len(draft) <= 200, draft)
        self.assertEqual(len(draft.splitlines()), 3)
        for line, label in zip(draft.splitlines(), ("现象：", "影响：", "进展：")):
            self.assertIn(label, line)
        self.assertNotRegex(draft, r"预计|保证|一定|尽快恢复|分钟内恢复|已定位|告警告警|[！!]")
        self.assertTrue(any("人工" in item for item in data["pending_confirmation"]))
        return data

    def test_critical_dominates_mixed_batch(self):
        self.check_level(batch(event("minor"), event("critical"), event()), "P1", 5)

    def test_major_without_interruption(self):
        data = self.check_level(batch(event("warning"), event()), "P2", 15)
        self.assertIn("射频单元驻波比越限", data["draft"])
        self.assertNotIn("待会诊确认", data["draft"])

    def test_low_severities(self):
        for severity in ("minor", "warning"):
            with self.subTest(severity=severity):
                self.check_level(batch(event(severity)), "P3", 240)

    def test_impact_overrides_severity(self):
        for title in ("小区退服", "小区退出服务", "链路中断", "业务中断"):
            with self.subTest(title=title):
                data = self.check_level(batch(event("minor", titles=["其他", title])), "P1", 5)
                self.assertIn(title, data["draft"])
        self.check_level(batch(event(service_interrupted=True)), "P1", 5)
        self.check_level(batch(event("warning", alarm_code="W-CELL-OOS", titles=[])), "P1", 5)

    def test_three_templates_render_without_fallback(self):
        for severity, level, minutes, next_step in (
            ("critical", "P1", 5, "核查业务可用性"),
            ("major", "P2", 15, "复核设备指标"),
            ("warning", "P3", 240, "按巡检计划"),
        ):
            with self.subTest(level=level):
                data = self.check_level(batch(event(severity, titles=["电源模块告警"])), level, minutes)
                self.assertIn(next_step, data["draft"])
                self.assertIn("电源模块告警", data["draft"])

    def test_flap_switch_and_negation_do_not_prove_interruption(self):
        data = self.check_level(batch(event(titles=["链路频繁闪断", "保护倒换发生", "未发生业务中断"])),
                                "P2", 15)
        self.assertNotIn("未发生业务中断", data["draft"])

    def test_critical_downgrade_is_an_error_not_a_lower_draft(self):
        for level in ("P2", "P3"):
            with self.subTest(level=level), patch.object(agent, "_select_level", return_value=level):
                result = agent.run(batch(event("critical")))
                self.assertEqual(result.verdict, "error")
                self.assertIn("critical", result.error)
                self.assertFalse(result.data.get("draft"))
                self.assertFalse(result.data.get("level"))

    def test_unresolved_conflict_has_exact_prefix(self):
        b = batch(event(), conflicts=[{"event_ids": ["EVT-01"], "reason": "已定位为传输故障"}])
        data = self.check_level(b, "P2", 15)
        self.assertTrue(data["draft"].startswith("初步判断，待会诊确认"))
        self.assertTrue(any("会诊" in item for item in data["pending_confirmation"]))

    def test_domain_conflict_is_not_silenced(self):
        data = self.check_level(batch(event(judgements=[{"verdict": "conflict"}])), "P2", 15)
        self.assertTrue(data["draft"].startswith("初步判断，待会诊确认"))

    def test_unverified_text_never_becomes_a_fact(self):
        text = "疑似光缆断裂，影响三万用户，已派人抢修，预计 30 分钟内恢复！"
        b = batch(event(titles=[text], ne="某路口", judgements=[{"verdict": "degraded", "conclusion": text}]),
                  groups=[{"confidence": 1.0, "conclusion": text}], notes=[text])
        data = self.check_level(b, "P2", 15)
        self.assertNotRegex(data["draft"], "某路口|光缆|三万|抢修|疑似")
        self.assertTrue(any("专业域" in p for p in data["pending_confirmation"]))

    def test_template_promises_blocked_after_rendering(self):
        template = agent._template("P1")
        for term in ("预计", "保证", "一定", "尽快恢复", "30 分钟内恢复", "十分钟内恢复", "已定位", "保 证"):
            with self.subTest(term=term), patch.object(agent, "_template", return_value=template + term):
                data = self.check_level(batch(event("critical"), conflicts=["待核实"]), "P1", 5)
                self.assertNotIn(term, data["draft"])
                self.assertTrue(data["draft"].startswith("初步判断，待会诊确认"))
                self.assertTrue(any("改写" in p for p in data["pending_confirmation"]))

    def test_second_failed_check_withholds_draft(self):
        with patch.object(agent, "_check", return_value=False) as check:
            result = agent.run(batch(event()))
        self.assertEqual(check.call_count, 2)
        self.assertEqual(result.verdict, "error")
        self.assertFalse(result.data.get("draft"))

    def test_correlated_alert_keeps_its_own_time_and_ne(self):
        b = sample().with_upstream(events=[event("critical", ne="multi", alert_ids=["ALM-0020", "ALM-0021"],
                                                 titles=["链路频繁闪断", "小区退出服务"])])
        draft = self.check_level(b, "P1", 5)["draft"]
        self.assertIn("09:10:25，gNB-0402", draft)
        self.assertIn("小区退出服务", draft)
        self.assertIn("2 个网元编号", draft)
        self.assertNotRegex(draft, "09:10:00|可能|上游影响|multi")

    def test_only_linked_alerts_count_and_input_is_read_only(self):
        b = sample().with_upstream(events=[event(alert_ids=["ALM-0001", "ALM-0002"])])
        before = deepcopy(b)
        draft = self.check_level(b, "P2", 15)["draft"]
        self.assertIn("1 个网元编号", draft)
        self.assertEqual(b, before)

    def test_linked_critical_alert_cannot_be_masked_by_card(self):
        b = sample().with_upstream(events=[event("warning", alert_ids=["ALM-0011"])])
        data = self.check_level(b, "P1", 5)
        self.assertIn("信号丢失", data["draft"])

    def test_missing_details_have_no_fabricated_time_or_node(self):
        b = AlertBatch("minimal", "", "").with_upstream(events=[{"severity": "warning"}])
        data = self.check_level(b, "P3", 240)
        self.assertIn("时间待核实", data["draft"])
        self.assertIn("网元编号待核实", data["draft"])
        self.assertTrue(any("根因关联" in p for p in data["pending_confirmation"]))

    def test_missing_or_unknown_severity_cannot_default_to_p3(self):
        for b in (batch(), batch({}), batch(event("other"))):
            with self.subTest(b=b):
                result = agent.run(b)
                self.assertEqual(result.verdict, "error")
                self.assertFalse(result.data.get("draft"))

    def test_missing_p1_policy_is_not_a_reason_to_downgrade(self):
        with patch.object(Path, "read_text", return_value='{"levels":[{"level":"P2"}]}'):
            result = agent.run(batch(event("critical")))
        self.assertEqual(result.verdict, "error")
        self.assertFalse(result.data.get("draft"))

    @unittest.skipUnless(hasattr(signal, "SIGALRM"), "公共编排层依赖 POSIX SIGALRM")
    def test_full_batch_handoff_and_manual_gate(self):
        from src.orchestration.hierarchical_flow import run_batch

        report = run_batch(sample())
        self.assertEqual(report["action_gate"], "human")
        self.assertEqual(report["escalation"]["level"], "P1")
        self.assertIn("09:00:44，gNB-0217", report["notice_draft"])
        self.assertIn("P1 SLA 5 分钟", report["review"]["verdict_note"])


if __name__ == "__main__":
    unittest.main()
