"""A2 无线域研判 Agent —— 负责人：刘俊良（F25011528 / liulian1666）

任务书：docs/tasks/01-liujunliang-a2-wireless.md
skill：wireless-diagnosis（无线侧指标研判，只在本域下结论）

当前状态：骨架 v0，仅保证链路可跑通。实现与验收见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a2_wireless"


def run(batch: AlertBatch) -> AgentResult:
    # TODO(刘俊良): 读 batch.upstream["event"] 的告警与 kpi，按 SKILL.md 出域内结论；
    #   指标缺失返回 verdict="degraded"，data["needs_collect"] 列出要补的指标。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做无线域研判"],
        data={"domain": "wireless", "conclusion": None, "basis": [], "needs_collect": []},
    )
