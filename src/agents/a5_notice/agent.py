"""A5 升级与通告草稿 Agent —— 负责人：陈彦喆（F25015421 / felix1919810）

任务书：docs/tasks/04-chenyanzhe-a5-notice.md
skill：escalation-notice（定级 + 升级路径 + 只写已确认事实的通告草稿）

当前状态：骨架 v0，仅保证链路可跑通。实现与验收见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a5_notice"


def run(batch: AlertBatch) -> AgentResult:
    # TODO(陈彦喆): 读根因关联结论与 data/escalation.json，定升级等级与通知对象，出通告草稿；
    #   草稿只写已确认事实，永不自动发送（报告里 action_gate 恒为 human）。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未生成通告"],
        data={"level": None, "path": [], "notify": [], "draft": None, "pending_confirmation": ["通告待人工确认"]},
    )
