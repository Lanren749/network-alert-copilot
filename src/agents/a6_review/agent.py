"""A6 复盘与留痕 Agent —— 负责人：雷子恒（F25016326 / 17386007248-lang）

任务书：docs/tasks/05-leizhiheng-a6-review.md
skill：incident-review（时间线、压缩前后计数、SLA 与执行图留痕）

当前状态：骨架 v0，仅保证链路可跑通。实现与验收见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a6_review"


def run(batch: AlertBatch) -> AgentResult:
    # TODO(雷子恒): 读 upstream 的压缩统计、事件卡、域结论与 trace，出复盘稿；
    #   数据不全时标"数据不全"，绝不编造压缩率与时长。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未生成复盘"],
        data={"compression_ratio": None, "timeline": [], "sla_breaches": [], "gaps": ["骨架实现"]},
    )
