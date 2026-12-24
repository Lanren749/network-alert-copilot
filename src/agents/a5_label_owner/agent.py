"""A5 标签与负责人 Agent —— 负责人：雷子恒（F25016326 / 17386007248-lang）

任务书：docs/tasks/04-leizhiheng-a5-label-owner.md
skill：label-owner-map（标签映射 + CODEOWNERS 路由 + 优先级）

当前状态：骨架 v0，仅保证链路可跑通。真正实现由负责人补，验收标准见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a5_label_owner"


def run(req: TriageRequest) -> AgentResult:
    # TODO(雷子恒): 按 data/labels.json 与 data/codeowners.json 做映射，
    #   输出 data["labels"] / data["owners"] / data["priority"] 与指派依据。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做标签映射"],
        data={"labels": [], "owners": [], "priority": None, "basis": []},
    )
