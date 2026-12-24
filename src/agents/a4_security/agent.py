"""A4 安全分诊 Agent —— 负责人：韩迪升（F25011522 / SCP-10101）

任务书：docs/tasks/03-handisheng-a4-security.md
skill：security-triage（安全信号识别 + 私密升级 + SLA）

当前状态：骨架 v0，仅保证链路可跑通。真正实现由负责人补，验收标准见任务书。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a4_security"


def run(req: TriageRequest) -> AgentResult:
    # TODO(韩迪升): 识别安全信号、判严重度、定 SLA、给可公开字段白名单；
    #   一律 requires_human=True，禁止输出漏洞利用细节。
    return AgentResult(
        agent=AGENT_ID,
        verdict="escalate",
        confidence=0.0,
        evidence=["骨架实现，安全环节默认升级"],
        data={"severity": None, "sla_hours": None, "public_fields": [], "private_channel": True},
        requires_human=True,
    )
