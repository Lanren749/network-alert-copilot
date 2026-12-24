"""A3 传输域研判 Agent —— 负责人：方帝斯（F25011202 / fangdisi070903-boop）

任务书：docs/tasks/02-fangdisi-a3-transport.md
skill：transport-diagnosis（传输侧光功率/误码/保护倒换研判，不跨域下结论）

当前状态：骨架 v0，仅保证链路可跑通。实现与验收见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a3_transport"


def run(batch: AlertBatch) -> AgentResult:
    # TODO(方帝斯): 读上游事件卡的传输告警与 kpi（rx_power、ber、prot_switch），出域内结论；
    #   怀疑跨域时 verdict="conflict" 并 data["cross_domain_hint"] 指明嫌疑网元。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做传输域研判"],
        data={"domain": "transport", "conclusion": None, "basis": [], "cross_domain_hint": None},
    )
