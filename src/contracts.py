"""数据结构契约：所有 agent 的输入输出都走这里，任何人不许私自加字段。

对应 JSON Schema：docs/contracts/triage_request.schema.json / agent_result.schema.json
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# issue 类型域，也是路由表的 key
ISSUE_TYPES = ("bug", "feature", "question", "docs", "security")

# verdict 的公共取值；各 agent 可在自己 SKILL.md 里声明更细的取值，但必须能被编排层识别
VERDICTS = (
    "ok",              # 本环节处理完成，按路由表继续
    "needs_more_info", # 证据不足，需要追问提交者
    "duplicate",       # 判定为重复条目
    "escalate",        # 需要升级处理（安全升级 / 维护者介入）
    "unknown",         # 认不出来，兜底转人工
    "error",           # agent 内部失败
)


@dataclass
class TriageRequest:
    """一条待分诊的 issue。"""

    issue_id: str
    repo: str
    title: str
    body: str = ""
    author: str = ""
    labels: list[str] = field(default_factory=list)
    created_at: str = ""
    # 上游结论快照，形如 {"a1_router": {...}, "a2_evidence": {...}}
    upstream: dict[str, Any] = field(default_factory=dict)

    def with_upstream(self, results: dict[str, dict]) -> "TriageRequest":
        return TriageRequest(
            issue_id=self.issue_id,
            repo=self.repo,
            title=self.title,
            body=self.body,
            author=self.author,
            labels=list(self.labels),
            created_at=self.created_at,
            upstream=dict(results),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AgentResult:
    """单个 agent 的统一返回。字段一个都不能少，缺字段按契约违规处理。"""

    agent: str
    verdict: str
    confidence: float = 0.0
    evidence: list[str] = field(default_factory=list)
    data: dict[str, Any] = field(default_factory=dict)
    handoff: str | None = None
    requires_human: bool = False
    error: str | None = None
    latency_ms: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_result(result: AgentResult) -> list[str]:
    """契约校验，编排层每个环节都会调一次，返回问题列表（空表示合规）。"""

    problems: list[str] = []
    if not result.agent:
        problems.append("agent 不能为空")
    if result.verdict not in VERDICTS:
        problems.append(f"verdict 非法：{result.verdict}")
    if not 0.0 <= float(result.confidence) <= 1.0:
        problems.append(f"confidence 越界：{result.confidence}")
    if not isinstance(result.evidence, list):
        problems.append("evidence 必须是 list")
    if not isinstance(result.data, dict):
        problems.append("data 必须是 dict")
    return problems
