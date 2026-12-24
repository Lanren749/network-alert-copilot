"""编排层与压缩规则单测：改坏契约、丢告警、漏规则都会在这里红。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.contracts import AgentResult, AlertBatch, parse_batch, validate_result  # noqa: E402
from src.orchestration import registry  # noqa: E402
from src.orchestration.hierarchical_flow import run_batch  # noqa: E402


def _load() -> AlertBatch:
    raw = json.loads((ROOT / "data" / "alerts" / "batch-001.json").read_text(encoding="utf-8"))
    return parse_batch(raw)


BATCH = _load()


def _empty_batch() -> AlertBatch:
    return AlertBatch(batch_id="EMPTY", window_start="", window_end="", alerts=[])


def _stub(agent: str, verdict: str = "ok", **kwargs):
    def _run(batch: AlertBatch) -> AgentResult:
        return AgentResult(agent=agent, verdict=verdict, **kwargs)

    return _run


def _boom(agent: str):
    def _run(batch: AlertBatch) -> AgentResult:
        raise RuntimeError("模拟 agent 内部崩溃")

    return _run


class TestPipeline(unittest.TestCase):
    def setUp(self):
        self.report = run_batch(BATCH)

    def test_batch_shape(self):
        self.assertEqual(len(BATCH.alerts), 40)
        self.assertEqual(self.report["raw_alerts"], 40)

    def test_no_alert_lost(self):
        kept = sum(event["alert_count"] for event in self.report["events"])
        self.assertEqual(kept, 40)

    def test_compression_actually_happens(self):
        self.assertLess(self.report["event_count"], 40)
        self.assertGreater(self.report["suppressed"], 0)

    def test_all_six_rules_hit(self):
        rules = {rule for event in self.report["events"] for rule in event["rules"]}
        self.assertTrue({"R1", "R2", "R3", "R4", "R5", "R6"}.issubset(rules), rules)

    def test_storm_detected(self):
        self.assertGreaterEqual(self.report["storm_events"], 1)
        self.assertTrue(any(event["storm"] for event in self.report["events"]))

    def test_mixed_event_goes_to_both_domains(self):
        mixed = [event for event in self.report["events"] if event["domain"] == "mixed"]
        self.assertTrue(mixed, "应存在跨域事件卡")
        agents = {j["agent"] for j in mixed[0]["judgements"]}
        self.assertEqual(agents, {"a2_wireless", "a3_transport"})

    def test_core_event_falls_back_to_human(self):
        core = [event for event in self.report["events"] if event["ne"] == "CORE-MME-01"]
        self.assertTrue(core)
        self.assertIsNone(core[0]["judgements"][0]["agent"])
        self.assertEqual(self.report["decision"], "human")

    def test_action_gate_always_human(self):
        self.assertEqual(self.report["action_gate"], "human")

    def test_unmatched_alerts_kept(self):
        self.assertGreaterEqual(self.report["unmatched_kept"], 1)

    def test_empty_batch_degrades_gracefully(self):
        report = run_batch(_empty_batch())
        self.assertEqual(report["decision"], "human")
        self.assertEqual(report["raw_alerts"], 0)

    def test_agent_crash_degrades_to_human(self):
        agents = dict(registry.AGENTS)
        agents["a2_wireless"] = _boom("a2_wireless")
        report = run_batch(BATCH, agents=agents)
        self.assertEqual(report["decision"], "human")
        self.assertTrue(any(row["verdict"] == "error" for row in report["trace"]))

    def test_contract_violation_is_caught(self):
        agents = dict(registry.AGENTS)
        agents["a1_compress"] = _stub("a1_compress", verdict="猜的")
        report = run_batch(BATCH, agents=agents)
        self.assertEqual(report["decision"], "human")
        self.assertTrue(any("契约违规" in (row["error"] or "") for row in report["trace"]))

    def test_sla_is_computable_after_a5(self):
        """A5 接入后 A6 必须能算出 SLA，不能停在「无法判定」。"""

        note = (self.report["review"] or {}).get("verdict_note") or ""
        self.assertNotIn("无法判定", note)
        self.assertIn("SLA", note)

    def test_root_causes_and_notice_filled_after_a4_a5(self):
        """A4/A5 接入后的契约回归：根因组、定级、草稿都不再为空。"""

        self.assertTrue(self.report["root_causes"], "A4 应产出根因分组")
        self.assertIn(self.report["escalation"]["level"], ("P1", "P2", "P3"))
        self.assertTrue(self.report["notice_draft"])


class TestContract(unittest.TestCase):
    def test_valid_result_has_no_problem(self):
        self.assertEqual(validate_result(AgentResult(agent="a1_compress", verdict="ok")), [])

    def test_illegal_verdict_reported(self):
        self.assertTrue(validate_result(AgentResult(agent="a1_compress", verdict="猜的")))

    def test_confidence_out_of_range_reported(self):
        self.assertTrue(validate_result(AgentResult(agent="a1_compress", verdict="ok", confidence=1.5)))


if __name__ == "__main__":
    unittest.main()
