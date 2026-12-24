"""A4 跨域根因关联单测 —— 韩迪升（F25011522 / SCP-10101）

覆盖任务书里的 4 条失败模式（时间超窗 / 两域各认本方根因 / 拓扑查不到网元 / 噪声入组），
外加跨域并组、冲突保留、只读边界与真实批次联调，共 23 条。
运行：python3 -m unittest tests.test_a4_rootcause -v
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.agents.a1_compress import agent as a1  # noqa: E402
from src.agents.a2_wireless import agent as a2  # noqa: E402
from src.agents.a3_transport import agent as a3  # noqa: E402
from src.agents.a4_rootcause import agent as a4  # noqa: E402
from src.contracts import AgentResult, Alert, AlertBatch, parse_batch, validate_result  # noqa: E402

WIRELESS_DEFER = "无线侧发现越限（在线用户数），但存在跨域嫌疑：ALM-X 文本/拓扑含“回传”；本结论仅无线侧，不下跨域判断"
WIRELESS_OWN = "判定为无线侧原因：驻波比越限（仅无线侧）"
WIRELESS_QUIET = "无线侧未见越限：驻波比未越门限（仅无线侧）"
TRANSPORT_DEFER = "OTN 网元 OTN-3401，链路 LNK-812 出现 链路闪断 9 次；判定为传输侧原因；同事件存在无线告警 gNB-0402，只报嫌疑不断言因果"
TRANSPORT_OWN = "OTN 网元 OTN-3301、OTN-3302，链路 LNK-771 出现 链路信号丢失（T-LOS）；判定为传输侧原因"

ROUTES = {"wireless": ["a2_wireless"], "transport": ["a3_transport"],
          "mixed": ["a2_wireless", "a3_transport"]}
AGENT_FN = {"a2_wireless": a2.run, "a3_transport": a3.run}


def _alert(
    alert_id: str,
    ne: str,
    domain: str,
    *,
    code: str = "W-CELL-OOS",
    raised_at: str = "2026-12-24T09:10:00+08:00",
    link_id: str | None = None,
    parent_ne: str | None = None,
    kpi: dict | None = None,
) -> Alert:
    return Alert(
        alert_id=alert_id,
        ne=ne,
        domain=domain,
        alarm_code=code,
        title="",
        severity="major",
        raised_at=raised_at,
        link_id=link_id,
        parent_ne=parent_ne,
        kpi=dict(kpi or {}),
    )


def _judgement(agent: str | None, verdict: str, conclusion: str, confidence: float = 0.8) -> dict:
    return {"agent": agent, "verdict": verdict, "confidence": confidence, "conclusion": conclusion}


def _card(
    event_id: str,
    alerts: list[Alert],
    judgements: list[dict],
    *,
    rules: list[str] | None = None,
    domain: str | None = None,
) -> dict:
    domains = {a.domain for a in alerts}
    return {
        "event_id": event_id,
        "ne": alerts[0].ne if len({a.ne for a in alerts}) == 1 else "multi",
        "domain": domain or (alerts[0].domain if len(domains) == 1 else "mixed"),
        "severity": "major",
        "raised_at": alerts[0].raised_at,
        "alert_ids": [a.alert_id for a in alerts],
        "titles": ["" for _ in alerts],
        "rules": rules or ["R1"],
        "storm": False,
        "duplicate_count": 0,
        "kpi_correlation": None,
        "unmatched": rules == ["R0-未命中"],
        "judgements": judgements,
    }


def _run(cards: list[dict], alerts: list[Alert]) -> AgentResult:
    batch = AlertBatch(
        batch_id="BATCH-TEST",
        window_start="2026-12-24T09:00:00+08:00",
        window_end="2026-12-24T10:15:00+08:00",
        alerts=alerts,
        upstream={"events": cards},
    )
    return a4.run(batch)


def _pipeline_batch() -> tuple[AlertBatch, AgentResult]:
    """按编排层口径真实跑 A1→A2/A3，再交给 A4，用于联调断言。"""

    raw = json.loads((ROOT / "data" / "alerts" / "batch-001.json").read_text(encoding="utf-8"))
    batch = parse_batch(raw)
    compressed = a1.run(batch)
    events: list[dict] = []
    for event in compressed.data["events"]:
        judgements: list[dict] = []
        targets = ROUTES.get(str(event.get("domain")))
        if not targets:
            event["judgements"] = [
                _judgement(None, "unknown", f"域 {event.get('domain')} 不在无线/传输两个专业域内，转人工会诊", 0.0)
            ]
            events.append(event)
            continue
        for name in targets:
            result = AGENT_FN[name](batch.with_upstream(a1_compress=compressed.data, event=event))
            judgements.append(
                _judgement(name, result.verdict, result.data.get("conclusion") or "", result.confidence)
            )
        event["judgements"] = judgements
        events.append(event)
    ctx = batch.with_upstream(a1_compress=compressed.data, events=events)
    return ctx, a4.run(ctx)


class TestCrossDomainGroup(unittest.TestCase):
    """并组：拓扑 + 时间窗 + 结论不互否 三者同时成立才并。"""

    def test_mixed_event_internal_parent_child_merged(self):
        alerts = [
            _alert("ALM-T1", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812", kpi={"flap_times": 9}),
            _alert("ALM-W1", "gNB-0402", "wireless", parent_ne="OTN-3401"),
        ]
        cards = [_card("EVT-03", alerts, [
            _judgement("a2_wireless", "conflict", WIRELESS_DEFER, 0.6),
            _judgement("a3_transport", "conflict", TRANSPORT_DEFER, 0.72),
        ])]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "ok", result.evidence)
        self.assertFalse(result.requires_human)
        self.assertEqual(len(result.data["groups"]), 1)
        group = result.data["groups"][0]
        self.assertEqual(group["event_ids"], ["EVT-03"])
        self.assertEqual(group["domain_span"], ["transport", "wireless"])
        self.assertTrue(group["cross_domain"])
        self.assertEqual(set(group["nodes"]), {"OTN-3401", "gNB-0402"})
        self.assertIn("同一根因", group["conclusion"])
        self.assertTrue(any("挂在" in b for b in group["basis"]), group["basis"])

    def test_cross_event_parent_child_merged_within_window(self):
        alerts = [
            _alert("ALM-T2", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812",
                   raised_at="2026-12-24T09:10:00+08:00"),
            _alert("ALM-W2", "gNB-0402", "wireless", parent_ne="OTN-3401",
                   raised_at="2026-12-24T09:11:30+08:00"),
        ]
        cards = [
            _card("EVT-10", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
            _card("EVT-11", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "ok", result.evidence)
        self.assertEqual(len(result.data["groups"]), 1)
        group = result.data["groups"][0]
        self.assertEqual(group["event_ids"], ["EVT-10", "EVT-11"])
        self.assertEqual(group["domain_span"], ["transport", "wireless"])
        self.assertIn("90s 在时间窗内", group["conclusion"])

    def test_merge_uses_declared_parent_when_net_absent_from_topology(self):
        alerts = [
            _alert("ALM-T3", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812"),
            _alert("ALM-W3", "gNB-0999", "wireless", parent_ne="OTN-3401"),
        ]
        cards = [
            _card("EVT-20", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
            _card("EVT-21", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "ok", result.evidence)
        self.assertEqual(len(result.data["groups"]), 1)
        self.assertEqual(result.data["groups"][0]["nodes"][0], "OTN-3401")

    def test_same_domain_events_not_merged(self):
        alerts = [
            _alert("ALM-W4", "gNB-0217", "wireless", code="W-RRU-VSWR"),
            _alert("ALM-W5", "gNB-0402", "wireless", parent_ne="OTN-3401"),
        ]
        cards = [
            _card("EVT-30", [alerts[0]], [_judgement("a2_wireless", "ok", WIRELESS_OWN, 0.9)]),
            _card("EVT-31", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(len(result.data["groups"]), 2, "同域并组属于 A1 的职责，A4 不重复做")


class TestFailureModes(unittest.TestCase):
    """任务书点名的四种失败模式。"""

    def test_time_window_exceeded_not_merged(self):
        alerts = [
            _alert("ALM-T4", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812",
                   raised_at="2026-12-24T09:00:00+08:00"),
            _alert("ALM-W6", "gNB-0402", "wireless", parent_ne="OTN-3401",
                   raised_at="2026-12-24T09:20:00+08:00"),
        ]
        cards = [
            _card("EVT-40", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
            _card("EVT-41", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(len(result.data["groups"]), 2)
        self.assertTrue(any("超过 600s 窗口" in note for note in result.data["notes"]), result.data["notes"])
        self.assertEqual(result.data["conflicts"], [])

    def test_time_window_boundary_merged(self):
        alerts = [
            _alert("ALM-T5", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812",
                   raised_at="2026-12-24T09:00:00+08:00"),
            _alert("ALM-W7", "gNB-0402", "wireless", parent_ne="OTN-3401",
                   raised_at="2026-12-24T09:10:00+08:00"),
        ]
        cards = [
            _card("EVT-42", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
            _card("EVT-43", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(len(result.data["groups"]), 1, "600s 边界应并组")

    def test_two_domains_each_claim_own_registers_conflict(self):
        alerts = [
            _alert("ALM-T6", "OTN-3301", "transport", code="T-LOS", link_id="LNK-771",
                   raised_at="2026-12-24T09:05:00+08:00"),
            _alert("ALM-W8", "gNB-0217", "wireless", code="W-RRU-VSWR",
                   raised_at="2026-12-24T09:00:12+08:00"),
        ]
        cards = [
            _card("EVT-01", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_OWN, 0.92)]),
            _card("EVT-02", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "conflict")
        self.assertTrue(result.requires_human)
        self.assertEqual(result.data["groups"], [], "冲突事件不得被并组，也不得单独成组替代结论")
        self.assertEqual(len(result.data["conflicts"]), 1)
        conflict = result.data["conflicts"][0]
        self.assertEqual(conflict["event_ids"], ["EVT-01", "EVT-02"])
        self.assertEqual(conflict["decision"], "human")
        self.assertEqual(conflict["agents"], ["a2_wireless", "a3_transport"])
        self.assertIn("各认本方根因", conflict["reason"])
        self.assertTrue(any("不选边" in note for note in result.data["notes"]))

    def test_same_event_contradiction_registers_conflict(self):
        alerts = [
            _alert("ALM-T7", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812"),
            _alert("ALM-W9", "gNB-0402", "wireless"),
        ]
        cards = [_card("EVT-50", alerts, [
            _judgement("a2_wireless", "ok", WIRELESS_OWN, 0.9),
            _judgement("a3_transport", "ok", TRANSPORT_OWN, 0.86),
        ])]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "conflict")
        self.assertEqual(result.data["groups"], [])
        self.assertEqual(result.data["conflicts"][0]["event_ids"], ["EVT-50"])
        self.assertEqual(result.data["conflicts"][0]["decision"], "human")

    def test_noise_event_never_grouped(self):
        alerts = [
            _alert("ALM-N1", "gNB-0402", "wireless"),
            _alert("ALM-T8", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812"),
        ]
        cards = [
            _card("EVT-06", [alerts[0]], [_judgement("a2_wireless", "ok", WIRELESS_OWN, 0.9)],
                  rules=["R0-未命中"]),
            _card("EVT-60", [alerts[1]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
        ]
        result = _run(cards, alerts)

        grouped = {eid for group in result.data["groups"] for eid in group["event_ids"]}
        self.assertNotIn("EVT-06", grouped)
        self.assertIn("EVT-60", grouped)
        self.assertTrue(any("噪声事件" in note and "EVT-06" in note for note in result.data["notes"]),
                        result.data["notes"])

    def test_topology_missing_net_returns_degraded_and_names_ne(self):
        alerts = [
            _alert("ALM-T9", "OTN-3401", "transport", code="T-LINK-FLAP", link_id="LNK-812"),
            _alert("ALM-W10", "gNB-9999", "wireless"),
        ]
        cards = [_card("EVT-70", alerts, [
            _judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5),
            _judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9),
        ])]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "degraded")
        self.assertTrue(result.requires_human)
        notes = "\n".join(result.data["notes"])
        self.assertIn("gNB-9999", notes)
        self.assertIn("无此网元", notes)

    def test_declared_parent_absent_from_topology_degrades(self):
        alerts = [_alert("ALM-W11", "gNB-0402", "wireless", parent_ne="OTN-9999")]
        cards = [_card("EVT-71", alerts, [_judgement("a2_wireless", "ok", WIRELESS_QUIET, 0.5)])]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "degraded")
        self.assertIn("OTN-9999", "\n".join(result.data["notes"]))

    def test_declared_link_absent_from_topology_degrades(self):
        alerts = [_alert("ALM-T10", "OTN-9998", "transport", code="T-LOS", link_id="LNK-999")]
        cards = [_card("EVT-72", alerts, [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)])]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "degraded")
        self.assertIn("LNK-999", "\n".join(result.data["notes"]))


class TestBoundaries(unittest.TestCase):
    """边界：数据不足、兜底会诊、无上游、契约、只读。"""

    def test_degraded_judgement_not_grouped(self):
        alerts = [_alert("ALM-T11", "OTN-3502", "transport", code="T-BER-HIGH", link_id="LNK-903")]
        cards = [_card("EVT-05", alerts, [
            _judgement("a3_transport", "degraded", "关键传输指标缺失，需先补采：ber", 0.55),
        ])]
        result = _run(cards, alerts)

        self.assertEqual(result.data["groups"], [])
        self.assertTrue(any("未并入任何根因组" in note for note in result.data["notes"]), result.data["notes"])

    def test_core_event_goes_human_and_not_grouped(self):
        alerts = [_alert("ALM-C1", "CORE-MME-01", "core", code="C-MME-LOAD-HIGH")]
        cards = [_card("EVT-14", alerts, [
            _judgement(None, "unknown", "域 core 不在无线/传输两个专业域内，转人工会诊", 0.0),
        ], domain="core")]
        result = _run(cards, alerts)

        self.assertEqual(result.data["groups"], [])
        self.assertTrue(any("转人工会诊" in note for note in result.data["notes"]), result.data["notes"])

    def test_conflict_event_excluded_but_others_still_grouped(self):
        alerts = [
            _alert("ALM-T12", "OTN-3301", "transport", code="T-LOS", link_id="LNK-771",
                   raised_at="2026-12-24T09:05:00+08:00"),
            _alert("ALM-W12", "gNB-0217", "wireless", raised_at="2026-12-24T09:00:12+08:00"),
            _alert("ALM-T13", "OTN-3210", "transport", code="T-FAN-FAIL",
                   raised_at="2026-12-24T10:02:00+08:00"),
        ]
        cards = [
            _card("EVT-01", [alerts[1]], [_judgement("a2_wireless", "ok", WIRELESS_OWN, 0.92)]),
            _card("EVT-02", [alerts[0]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.9)]),
            _card("EVT-16", [alerts[2]], [_judgement("a3_transport", "ok", TRANSPORT_OWN, 0.72)]),
        ]
        result = _run(cards, alerts)

        self.assertEqual(result.verdict, "conflict")
        grouped = {eid for group in result.data["groups"] for eid in group["event_ids"]}
        self.assertEqual(grouped, {"EVT-16"})

    def test_no_upstream_returns_unknown(self):
        batch = AlertBatch(batch_id="EMPTY", window_start="", window_end="", alerts=[])
        result = a4.run(batch)

        self.assertEqual(result.verdict, "unknown")
        self.assertTrue(result.requires_human)
        self.assertEqual(result.data["groups"], [])
        self.assertEqual(result.data["conflicts"], [])

    def test_result_passes_contract(self):
        _, result = _pipeline_batch()
        self.assertEqual(validate_result(result), [])
        self.assertTrue(0.0 <= result.confidence <= 1.0)
        for group in result.data["groups"]:
            for key in ("group_id", "event_ids", "nodes", "domain_span", "conclusion", "confidence"):
                self.assertIn(key, group)
            self.assertTrue(0.0 <= group["confidence"] <= 1.0)

    def test_read_only_no_action_generated(self):
        _, result = _pipeline_batch()
        text = json.dumps(result.data, ensure_ascii=False)
        for verb in ("重启", "断网", "割接", "下发", "自动倒换"):
            self.assertNotIn(verb, text)


class TestRealBatch(unittest.TestCase):
    """真实批次联调：EVT-03 跨域并组、噪声不入组、两域矛盾转人工。"""

    @classmethod
    def setUpClass(cls):
        cls.batch, cls.result = _pipeline_batch()
        cls.groups = cls.result.data["groups"]
        cls.grouped = {eid for group in cls.groups for eid in group["event_ids"]}

    def test_evt03_merged_as_cross_domain_group(self):
        groups = [group for group in self.groups if "EVT-03" in group["event_ids"]]
        self.assertEqual(len(groups), 1, self.result.data["notes"])
        group = groups[0]
        self.assertEqual(group["domain_span"], ["transport", "wireless"])
        self.assertTrue(group["cross_domain"])
        self.assertEqual(set(group["nodes"]), {"OTN-3401", "gNB-0402"})

    def test_noise_events_never_grouped(self):
        noise = {
            event["event_id"] for event in self.batch.upstream["events"]
            if "R0-未命中" in event.get("rules", [])
        }
        self.assertIn("EVT-06", noise)
        self.assertEqual(noise & self.grouped, set())

    def test_competing_root_causes_go_to_human(self):
        self.assertEqual(self.result.verdict, "conflict")
        self.assertTrue(self.result.requires_human)
        conflicts = {eid for item in self.result.data["conflicts"] for eid in item["event_ids"]}
        self.assertEqual(conflicts, {"EVT-01", "EVT-02"})
        self.assertNotIn("EVT-01", self.grouped)
        self.assertNotIn("EVT-02", self.grouped)
        self.assertTrue(all(item["decision"] == "human" for item in self.result.data["conflicts"]))


class TestAssets(unittest.TestCase):
    """交付物自检：拓扑文件里确实有本 skill 依赖的父子关系。"""

    def test_topology_file_shape(self):
        topo = json.loads((ROOT / "data" / "topology.json").read_text(encoding="utf-8"))
        pairs = {(row["parent"], row["child"]) for row in topo["parent_child"]}
        self.assertIn(("OTN-3401", "gNB-0402"), pairs)
        self.assertIn(("OTN-3301", "gNB-0217"), pairs)
        self.assertIn("LNK-812", topo["links"])

    def test_window_constant_documented(self):
        self.assertEqual(a4.WINDOW_S, 600)
        self.assertEqual(a4.AGENT_ID, "a4_rootcause")


if __name__ == "__main__":
    unittest.main()
