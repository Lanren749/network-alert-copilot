"""A4 跨域根因关联 Agent —— 负责人：韩迪升（F25011522 / SCP-10101）

任务书：docs/tasks/03-handisheng-a4-rootcause.md
skill：cross-domain-rootcause（拓扑 + 时间窗判定同一根因，冲突只登记不抹平）

当前状态：骨架 v0，仅保证链路可跑通。实现与验收见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a4_rootcause"


def run(batch: AlertBatch) -> AgentResult:
    # TODO(韩迪升): 汇总各事件卡的 judgements 与 data/topology.json，判同一根因、记跨域冲突；
    #   冲突返回 verdict="conflict"，绝不自动选一个结论抹平。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做跨域关联"],
        data={"groups": [], "conflicts": [], "notes": []},
    )
