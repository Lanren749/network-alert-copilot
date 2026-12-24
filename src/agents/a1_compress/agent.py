"""A1 告警压缩 Agent —— 负责人：宋佳威（F25015437 / Lanren749）

任务书：docs/tasks/00-songjiawei-a1-compress.md
skill：alarm-compress（6 条主力压缩规则 + 风暴抑制 + 不丢告警）

职责：把几十条原始告警压成事件卡。没命中规则的告警单独成卡，绝不丢弃。
规则阈值全部来自 data/compression_rules.json 的 params 段，不在代码里硬编码。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from src.contracts import SEVERITY_ORDER, AgentResult, Alert, AlertBatch

AGENT_ID = "a1_compress"
RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "compression_rules.json"

# 配置文件缺失或字段不全时的兜底值
DEFAULT_PARAMS: dict[str, dict] = {
    "R1": {"window_s": 600},
    "R2": {"window_s": 300},
    "R3": {"match": "link_id"},
    "R4": {"match": "role_primary_vs_backup"},
    "R5": {"window_s": 60, "min_alerts": 5},
    "R6": {"window_s": 600, "kpi_tolerance_ratio": 3.0, "require_kpi": False},
}


def load_params(path: Path | str | None = None) -> dict[str, dict]:
    """读规则配置；读不到或字段不全就退回默认值，绝不让整条链路挂掉。"""

    params = {key: dict(value) for key, value in DEFAULT_PARAMS.items()}
    target = Path(path) if path else RULES_PATH
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return params
    configured = raw.get("params") or {}
    for rule_id, values in configured.items():
        if rule_id in params and isinstance(values, dict):
            params[rule_id].update(values)
    return params


def _ts(value: str) -> float:
    return datetime.fromisoformat(value).timestamp()


def _find(parent: list[int], x: int) -> int:
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x


def _union(parent: list[int], i: int, j: int) -> None:
    ri, rj = _find(parent, i), _find(parent, j)
    if ri != rj:
        parent[rj] = ri


def _same_parent(a: Alert, b: Alert) -> bool:
    return bool(a.parent_ne == b.ne or b.parent_ne == a.ne or (a.parent_ne and a.parent_ne == b.parent_ne))


def _kpi_correlation(a: Alert, b: Alert, tolerance: float) -> str:
    """R6 的 KPI 参与判定：同键且量级可比 → strong，否则 weak（不影响合并，只影响置信说明）。"""

    keys = set(a.kpi) & set(b.kpi)
    for key in keys:
        left, right = a.kpi[key], b.kpi[key]
        if not isinstance(left, (int, float)) or not isinstance(right, (int, float)):
            continue
        high, low = max(abs(float(left)), abs(float(right))), min(abs(float(left)), abs(float(right)))
        if low > 0 and high / low <= tolerance:
            return "strong"
    return "weak"


def _pairs(alerts: list[Alert], p: dict[str, dict]):
    """两两判定合并关系；命中任一条即合并，规则优先级 R1 > R3 > R6 > R2。"""

    for i in range(len(alerts)):
        for j in range(i + 1, len(alerts)):
            a, b = alerts[i], alerts[j]
            dt = abs(_ts(a.raised_at) - _ts(b.raised_at))
            if a.ne == b.ne and a.alarm_code == b.alarm_code and dt <= p["R1"]["window_s"]:
                yield i, j
            elif a.link_id and a.link_id == b.link_id:
                yield i, j
            elif a.ne != b.ne and dt <= p["R6"]["window_s"] and _same_parent(a, b):
                yield i, j
            elif a.ne == b.ne and dt <= p["R2"]["window_s"]:
                yield i, j


def _group_rules(members: list[Alert], p: dict[str, dict]) -> tuple[list[str], int, str | None]:
    """算出一个事件卡命中了哪些规则、重复条数，以及 R6 的 KPI 相关性。"""

    rules: set[str] = set()
    correlation: str | None = None
    tolerance = p["R6"]["kpi_tolerance_ratio"]

    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            a, b = members[i], members[j]
            dt = abs(_ts(a.raised_at) - _ts(b.raised_at))
            if a.ne == b.ne and a.alarm_code == b.alarm_code and dt <= p["R1"]["window_s"]:
                rules.add("R1")
            if a.link_id and a.link_id == b.link_id:
                rules.add("R3")
            if a.ne != b.ne and dt <= p["R6"]["window_s"] and _same_parent(a, b):
                rules.add("R6")
                level = _kpi_correlation(a, b, tolerance)
                if correlation != "strong":
                    correlation = level
            if a.ne == b.ne and a.alarm_code != b.alarm_code and dt <= p["R2"]["window_s"]:
                rules.add("R2")

    if any(m.role == "backup" for m in members) and any(m.role == "primary" for m in members):
        rules.add("R4")

    duplicate = 0
    seen: set[tuple[str, str]] = set()
    for m in members:
        key = (m.ne, m.alarm_code)
        if key in seen:
            duplicate += 1
        else:
            seen.add(key)

    window, minimum = p["R5"]["window_s"], p["R5"]["min_alerts"]
    times = sorted(_ts(m.raised_at) for m in members)
    if any(times[i + minimum - 1] - times[i] <= window for i in range(max(0, len(times) - minimum + 1))):
        rules.add("R5")

    if "R6" not in rules:
        correlation = None
    return sorted(rules), duplicate, correlation


def run(batch: AlertBatch, params: dict[str, dict] | None = None) -> AgentResult:
    p = params or load_params()
    alerts = sorted(batch.alerts, key=lambda item: (item.raised_at, item.alert_id))
    if not alerts:
        return AgentResult(
            agent=AGENT_ID,
            verdict="unknown",
            confidence=0.0,
            evidence=["批次为空，无可压缩告警"],
            data={
                "events": [],
                "stats": {"raw": 0, "events": 0, "suppressed": 0, "unmatched_kept": 0, "storm_events": 0, "rule_hits": {}},
            },
            requires_human=True,
        )

    parent = list(range(len(alerts)))
    for i, j in _pairs(alerts, p):
        _union(parent, i, j)

    buckets: dict[int, list[Alert]] = {}
    for idx, alert in enumerate(alerts):
        buckets.setdefault(_find(parent, idx), []).append(alert)

    groups = sorted(buckets.values(), key=lambda members: min(m.raised_at for m in members))

    events: list[dict] = []
    rule_hits: dict[str, int] = {}
    unmatched = 0
    storm_events = 0

    for seq, members in enumerate(groups, start=1):
        members = sorted(members, key=lambda item: (item.raised_at, item.alert_id))
        rules, duplicate, correlation = _group_rules(members, p)
        for rule in rules:
            rule_hits[rule] = rule_hits.get(rule, 0) + 1

        domains = {m.domain for m in members}
        domain = members[0].domain if len(domains) == 1 else "mixed"
        nez = {m.ne for m in members}
        ne = members[0].ne if len(nez) == 1 else "multi"
        severity = min((m.severity for m in members), key=lambda s: SEVERITY_ORDER.get(s, 9))

        is_storm = "R5" in rules
        if is_storm:
            storm_events += 1
        if not rules:
            unmatched += 1

        events.append(
            {
                "event_id": f"EVT-{seq:02d}",
                "ne": ne,
                "domain": domain,
                "severity": severity,
                "raised_at": members[0].raised_at,
                "primary_alert_id": members[0].alert_id,
                "alert_ids": [m.alert_id for m in members],
                "titles": [m.title for m in members],
                "rules": rules or ["R0-未命中"],
                "storm": is_storm,
                "duplicate_count": duplicate,
                "kpi_correlation": correlation,
                "unmatched": not rules,
            }
        )

    stats = {
        "raw": len(alerts),
        "events": len(events),
        "suppressed": len(alerts) - len(events),
        "unmatched_kept": unmatched,
        "storm_events": storm_events,
        "rule_hits": rule_hits,
    }

    matched = len(events) - unmatched
    strong = sum(1 for event in events if event["kpi_correlation"] == "strong")
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=round(matched / len(events), 2),
        evidence=[
            f"{len(alerts)} 条原始告警压缩为 {len(events)} 张事件卡",
            f"命中规则：{', '.join(f'{k}×{v}' for k, v in sorted(rule_hits.items()))}",
            f"未命中保留 {unmatched} 条，风暴事件 {storm_events} 个，R6 强 KPI 相关 {strong} 个",
        ],
        data={"events": events, "stats": stats},
    )
