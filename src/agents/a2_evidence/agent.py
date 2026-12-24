"""A2 证据核查 Agent —— 负责人：刘俊良（F25011528 / liulian1666）

任务书：docs/tasks/01-liujunliang-a2-evidence.md
skill：repro-evidence-check（四类证据完整性核查）

当前状态：骨架 v0，仅保证链路可跑通。真正实现由负责人补，验收标准见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a2_evidence"


def run(req: TriageRequest) -> AgentResult:
    # TODO(刘俊良): 按 SKILL.md 实现四类证据抽取与完整性打分，
    #   缺件时返回 verdict="needs_more_info" 并填 data["ask_list"]。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做证据核查"],
        data={"missing_info": [], "reproducibility": None, "ask_list": [], "blocking": False},
    )
