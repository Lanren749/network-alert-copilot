"""A3 去重与关联 Agent —— 负责人：方帝斯（F25011202 / fangdisi070903-boop）

任务书：docs/tasks/02-fangdisi-a3-duplicate.md
skill：duplicate-linker（历史 issue/PR 相似检索与关联）

当前状态：骨架 v0，仅保证链路可跑通。真正实现由负责人补，验收标准见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a3_duplicate"


def run(req: TriageRequest) -> AgentResult:
    # TODO(方帝斯): 在 data/fixtures/issues.json 与 data/history/ 里做相似检索，
    #   命中则 verdict="duplicate" 并填 data["duplicate_of"] / data["similar"]。
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=0.0,
        evidence=["骨架实现，尚未做相似检索"],
        data={"duplicate_of": None, "similar": [], "top_score": 0.0},
    )
