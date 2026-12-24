"""编排层单测：任何人改坏契约或链路，这里会先红。"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.contracts import AgentResult, TriageRequest, validate_result  # noqa: E402
from src.orchestration import registry  # noqa: E402
from src.orchestration.router_flow import run_triage  # noqa: E402

FIXTURES = json.loads((ROOT / "data" / "fixtures" / "issues.json").read_text(encoding="utf-8"))["issues"]


def _req(issue_id: str) -> TriageRequest:
    raw = next(item for item in FIXTURES if item["issue_id"] == issue_id)
    return TriageRequest(
        issue_id=raw["issue_id"],
        repo=raw["repo"],
        title=raw["title"],
        body=raw["body"],
        author=raw["author"],
        labels=list(raw["labels"]),
        created_at=raw["created_at"],
    )


def _stub(agent: str, verdict: str = "ok", **kwargs):
    def _run(req: TriageRequest) -> AgentResult:
        return AgentResult(agent=agent, verdict=verdict, **kwargs)

    return _run


class TestPipeline(unittest.TestCase):
    def test_every_fixture_produces_trace(self):
        for raw in FIXTURES:
            report = run_triage(_req(raw["issue_id"]))
            self.assertEqual(report["issue_id"], raw["issue_id"])
            self.assertGreaterEqual(len(report["trace"]), 1)
            self.assertIn(report["decision"], ("auto", "human"))

    def test_unknown_type_goes_to_fallback(self):
        report = run_triage(_req("unk-001"))
        self.assertIsNone(report["type"])
        self.assertTrue(report["requires_human"])
        self.assertEqual(len(report["trace"]), 1)

    def test_security_issue_enters_security_chain(self):
        report = run_triage(_req("sec-001"))
        agents = [row["agent"] for row in report["trace"]]
        self.assertIn("a4_security", agents)
        self.assertTrue(report["requires_human"])

    def test_docs_issue_skips_evidence_agents(self):
        report = run_triage(_req("doc-001"))
        agents = [row["agent"] for row in report["trace"]]
        self.assertNotIn("a2_evidence", agents)
        self.assertNotIn("a3_duplicate", agents)

    def test_agent_crash_degrades_to_human(self):
        agents = dict(registry.AGENTS)
        agents["a2_evidence"] = _boom("a2_evidence")
        report = run_triage(_req("bug-001"), agents=agents)
        self.assertTrue(report["requires_human"])
        self.assertTrue(any(row["verdict"] == "error" for row in report["trace"]))

    def test_contract_violation_is_caught(self):
        agents = dict(registry.AGENTS)
        agents["a5_label_owner"] = _stub("a5_label_owner", verdict="不存在的取值")
        report = run_triage(_req("doc-001"), agents=agents)
        self.assertTrue(report["requires_human"])
        self.assertTrue(any("契约违规" in (row["error"] or "") for row in report["trace"]))

    def test_needs_more_info_skips_duplicate_check(self):
        agents = dict(registry.AGENTS)
        agents["a2_evidence"] = _stub(
            "a2_evidence", verdict="needs_more_info", data={"missing_info": ["缺版本信息"]}
        )
        report = run_triage(_req("bug-002"), agents=agents)
        agents_called = [row["agent"] for row in report["trace"]]
        self.assertNotIn("a3_duplicate", agents_called)
        self.assertIn("a5_label_owner", agents_called)


class TestContract(unittest.TestCase):
    def test_valid_result_has_no_problem(self):
        self.assertEqual(validate_result(AgentResult(agent="a1_router", verdict="ok")), [])

    def test_illegal_verdict_reported(self):
        problems = validate_result(AgentResult(agent="a1_router", verdict="猜的"))
        self.assertTrue(problems)

    def test_confidence_out_of_range_reported(self):
        problems = validate_result(AgentResult(agent="a1_router", verdict="ok", confidence=1.5))
        self.assertTrue(problems)


def _boom(agent: str):
    def _run(req: TriageRequest) -> AgentResult:
        raise RuntimeError("模拟 agent 内部崩溃")

    return _run


if __name__ == "__main__":
    unittest.main()
