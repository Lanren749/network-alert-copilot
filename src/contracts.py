"""数据结构契约：告警批次与 agent 返回，所有 agent 只认这里。

对应 JSON Schema：docs/contracts/alert_batch.schema.json / agent_result.schema.json
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

# 专业域：本项目只做无线、传输两个域，core 不在域内（出现即转人工）
DOMAINS = ("wireless", "transport", "core")

# 严重度，数字越小越严重
SEVERITY_ORDER = {"critical": 0, "major": 1, "minor": 2, "warning": 3}

# verdict 公共取值，编排层只认这些
VERDICTS = (
    "ok",        # 本环节结论可用
    "degraded",  # 数据缺失，结论降级（需采集）
    "conflict",  # 与其他域结论冲突，需会诊
    "escalate",  # 需升级人工处置
    "unknown",   # 认不出来，兜底转人工
    "error",     # agent 内部失败
)


@dataclass
class Alert:
    """一条原始告警。"""

    alert_id: str
    ne: str
    domain: str
    alarm_code: str
    title: str
    severity: str
    raised_at: str
    cleared_at: str | None = None
    link_id: str | None = None
    role: str | None = None          # primary / backup，用于主备伴生判定
    parent_ne: str | None = None     # 拓扑父网元，用于跨域同根因判定
    kpi: dict[str, Any] = field(default_factory=dict)
    text: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AlertBatch:
    """一个时间窗内的告警批次，也是编排层传给每个 agent 的载体。"""

    batch_id: str
    window_start: str
    window_end: str
    alerts: list[Alert] = field(default_factory=list)
    # 上游结论快照：{"a1_compress": {...}, "event": {...}, ...}
    upstream: dict[str, Any] = field(default_factory=dict)

    def with_upstream(self, **extra: Any) -> "AlertBatch":
        merged = dict(self.upstream)
        merged.update(extra)
        return AlertBatch(
            batch_id=self.batch_id,
            window_start=self.window_start,
            window_end=self.window_end,
            alerts=list(self.alerts),
            upstream=merged,
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("upstream", None)
        return data


@dataclass
class AgentResult:
    """单个 agent 的统一返回，字段一个都不能少。"""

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
    """契约校验，编排层每个环节调用一次。"""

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


def parse_batch(raw: dict[str, Any]) -> AlertBatch:
    """从 JSON 读入一个批次。"""

    alerts = [
        Alert(
            alert_id=item["alert_id"],
            ne=item["ne"],
            domain=item.get("domain", "wireless"),
            alarm_code=item["alarm_code"],
            title=item.get("title", ""),
            severity=item.get("severity", "warning"),
            raised_at=item["raised_at"],
            cleared_at=item.get("cleared_at"),
            link_id=item.get("link_id"),
            role=item.get("role"),
            parent_ne=item.get("parent_ne"),
            kpi=dict(item.get("kpi", {})),
            text=item.get("text", ""),
        )
        for item in raw["alerts"]
    ]
    return AlertBatch(
        batch_id=raw["batch_id"],
        window_start=raw.get("window_start", ""),
        window_end=raw.get("window_end", ""),
        alerts=alerts,
    )
