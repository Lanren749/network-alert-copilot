"""A1 告警压缩 Agent —— 负责人：宋佳威（F25015437 / Lanren749）

任务书：docs/tasks/00-songjiawei-a1-compress.md
skill：alarm-compress（6 条主力压缩规则 + 风暴抑制 + 不丢告警）

职责：把几十条原始告警压成事件卡。没命中规则的告警单独成卡，绝不丢弃。
"""

from __future__ import annotations

from datetime import datetime

from src.contracts import SEVERITY_ORDER, AgentResult, Alert, AlertBatch

AGENT_ID = "a1_compress"

# 6 条主力规则的窗口与阈值（改这里要同步 data/compression_rules.json）
DUPLICATE_WINDOW_S = 600   # R1 同网元同告警码重复上报
NEAR_WINDOW_S = 300        # R2 同网元邻近告警
PARENT_WINDOW_S = 600      # R6 拓扑父子网元同根因
STORM_WINDOW_S = 60        # R5 风暴时间窗
STORM_MIN_ALERTS = 5       # R5 风暴最小条数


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


def _pairs(alerts: list[Alert]):
    """两两判定合并关系，返回 (i, j, 规则号)。O(n²)，40~200 条量级够用。"""
    for i in range(len(alerts)):
        for j in range(i + 1, len(alerts)):
            a, b = alerts[i], alerts[j]
            dt = abs(_ts(a.raised_at) - _ts(b.raised_at))
            if a.ne == b.ne and a.alarm_code == b.alarm_code and dt <= DUPLICATE_WINDOW_S:
                yield i, j, "R1"
            elif a.link_id and a.link_id == b.link_id:
                yield i, j, "R3"
            elif dt <= PARENT_WINDOW_S and (
                a.parent_ne == b.ne or b.parent_ne == a.ne or (a.parent_ne and a.parent_ne == b.parent_ne)
            ):
                yield i, j, "R6"
            elif a.ne == b.ne and dt <= NEAR_WINDOW_S:
                yield i, j, "R2"


def _group_rules(members: list[Alert]) -> tuple[list[str], int]:
    """算出一个事件卡命中了哪些规则，以及重复条数。"""

    rules: set[str] = set()
    duplicate = 0
    seen: set[tuple[str, str]] = set()
    for i in range(len(members)):
        for j in range(i + 1, len(members)):
            a, b = members[i], members[j]
            dt = abs(_ts(a.raised_at) - _ts(b.raised_at))
            if a.ne == b.ne and a.alarm_code == b.alarm_code and dt <= DUPLICATE_WINDOW_S:
                rules.add("R1")
            if a.link_id and a.link_id == b.link_id:
                rules.add("R3")
            if dt <= PARENT_WINDOW_S and (
                a.parent_ne == b.ne or b.parent_ne == a.ne or (a.parent_ne and a.parent_ne == b.parent_ne)
            ):
                rules.add("R6")
            if a.ne == b.ne and a.alarm_code != b.alarm_code and dt <= NEAR_WINDOW_S:
                rules.add("R2")

    if any(m.role == "backup" for m in members) and any(m.role == "primary" for m in members):
        rules.add("R4")

    for m in members:
        key = (m.ne, m.alarm_code)
        if key in seen:
            duplicate += 1
        else:
            seen.add(key)

    span_times = sorted(_ts(m.raised_at) for m in members)
    storm = any(
        span_times[i + STORM_MIN_ALERTS - 1] - span_times[i] <= STORM_WINDOW_S
        for i in range(max(0, len(span_times) - STORM_MIN_ALERTS + 1))
    )
    if storm:
        rules.add("R5")

    return sorted(rules), duplicate


def run(batch: AlertBatch) -> AgentResult:
    alerts = sorted(batch.alerts, key=lambda item: (item.raised_at, item.alert_id))
    if not alerts:
        return AgentResult(
            agent=AGENT_ID,
            verdict="unknown",
            confidence=0.0,
            evidence=["批次为空，无可压缩告警"],
            data={"events": [], "stats": {"raw": 0, "events": 0, "suppressed": 0, "unmatched_kept": 0, "storm_events": 0}},
            requires_human=True,
        )

    parent = list(range(len(alerts)))
    for i, j, _rule in _pairs(alerts):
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
        rules, duplicate = _group_rules(members)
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
    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=round(matched / len(events), 2),
        evidence=[
            f"{len(alerts)} 条原始告警压缩为 {len(events)} 张事件卡",
            f"命中规则：{', '.join(f'{k}×{v}' for k, v in sorted(rule_hits.items()))}",
            f"未命中保留 {unmatched} 条，风暴事件 {storm_events} 个",
        ],
        data={"events": events, "stats": stats},
    )
