"""A6 回复草稿 Agent —— 负责人：陈彦喆（F25015421 / felix1919810）

任务书：docs/tasks/05-chenyanzhe-a6-reply.md
skill：reply-drafter（模板化草稿 + 依据引用 + 合规自检）

当前状态：骨架 v0，仅保证链路可跑通。真正实现由负责人补，验收标准见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a6_reply"


def run(req: TriageRequest) -> AgentResult:
    # TODO(陈彦喆): 按类型选模板生成草稿，逐句带依据引用。
    #   草稿永不自动发布 —— 由报告里的 reply_gate="human" 表达，agent 自身不设 requires_human。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未生成草稿"],
        data={"body": None, "citations": [], "pending_confirmation": ["草稿待人工确认"]},
    )
