"""A6: read-only incident review. Unknown is not zero and missing evidence is not success."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a6_review"
DATA_DIR = Path(__file__).resolve().parents[3] / "data"
STAGES = {
    "a1_compress": "告警压缩",
    "a2_wireless": "无线域研判",
    "a3_transport": "传输域研判",
    "a4_rootcause": "跨域并组",
    "a5_notice": "定级与通告草稿",
}
EXPECTED_DOMAINS = {
    "wireless": {"a2_wireless"},
    "transport": {"a3_transport"},
    "mixed": {"a2_wireless", "a3_transport"},
}


def _mapping(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list:
    return value if isinstance(value, list) else []


def _time(value: Any) -> datetime | None:
    """Only accept explicit timezone-aware source timestamps."""
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def _load_config(filename: str, gaps: list[str]) -> dict:
    try:
        raw = json.loads((DATA_DIR / filename).read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("应为对象")
        return raw
    except (OSError, ValueError, UnicodeError):
        gaps.append(f"数据不全：{filename} 配置缺失或无效")
        return {}


def _compression(batch: AlertBatch, a1: dict, events: Any, gaps: list[str]) -> float | None:
    stats = _mapping(a1.get("stats"))
    raw, count = stats.get("raw"), stats.get("events")
    if not batch.alerts or raw == 0:
        gaps.append("数据不全：原始告警数为 0 或空批次，压缩率不可计算")
        return None
    if type(raw) is not int or type(count) is not int or not (0 < count <= raw):
        gaps.append("数据不全：A1 原始告警数或事件卡数缺失/无效")
        return None
    if not isinstance(events, list) or not isinstance(a1.get("events"), list):
        gaps.append("数据不全：事件卡列表缺失，无法核对 A1 计数")
        return None
    if raw != len(batch.alerts) or count != len(events) or count != len(a1["events"]):
        gaps.append("数据不全：A1 统计与原始告警/事件卡实际计数不一致")
        return None
    # Audit the membership already supplied by A1; never replay compression rules.
    original = [a.alert_id for a in batch.alerts]
    membership = [aid for event in events for aid in _sequence(_mapping(event).get("alert_ids"))]
    source_membership = [aid for event in a1["events"] for aid in _sequence(_mapping(event).get("alert_ids"))]
    if (any(not isinstance(aid, str) for aid in membership + source_membership)
            or len(set(original)) != len(original)
            or Counter(membership) != Counter(original)
            or Counter(source_membership) != Counter(original)):
        gaps.append("数据不全：事件卡告警成员存在遗漏、重复或不一致")
        return None
    return round(count / raw, 2)


def _check_topology(batch: AlertBatch, gaps: list[str]) -> None:
    if not batch.alerts:
        return
    topology = _load_config("topology.json", gaps)
    if not topology:
        return
    known: set[str] = set()
    for link in _mapping(topology.get("links")).values():
        for end in _sequence(_mapping(link).get("ends")):
            name = _mapping(end).get("ne")
            if isinstance(name, str):
                known.add(name)
    for relation in _sequence(topology.get("parent_child")):
        for key in ("parent", "child"):
            name = _mapping(relation).get(key)
            if isinstance(name, str):
                known.add(name)
    # Refer to alert IDs, not device names, in review gaps.
    missing = [a.alert_id for a in batch.alerts if not a.ne or a.ne not in known]
    if missing:
        gaps.append("拓扑缺口：以下告警的网元无拓扑记录：" + "、".join(missing))


def _check_events(raw_events: Any, gaps: list[str]) -> None:
    if not isinstance(raw_events, list):
        gaps.append("数据不全：事件卡列表缺失")
        return
    for index, value in enumerate(raw_events, 1):
        event = _mapping(value)
        eid = event.get("event_id") or f"第{index}张事件卡（ID缺失）"
        judgements = _sequence(event.get("judgements"))
        expected = EXPECTED_DOMAINS.get(str(event.get("domain")), set())
        observed = set()
        for value in judgements:
            j = _mapping(value)
            agent = j.get("agent")
            verdict = j.get("verdict")
            if isinstance(agent, str) and j.get("conclusion"):
                observed.add(agent)
            if verdict in ("degraded", "error", "unknown", "conflict", "escalate"):
                gaps.append(f"{eid}：{agent or '无专业域'} 结论 {verdict}，待人工核对")
        if not observed or expected - observed:
            gaps.append(f"{eid}：域结论缺失或不完整")


def _timeline(batch: AlertBatch, trace: list, root: dict, notice: dict,
              gaps: list[str]) -> tuple[list[dict], datetime | None, datetime | None]:
    rows: list[tuple[datetime | None, dict]] = []

    def add(raw_at: Any, what: str, by: str) -> None:
        dt = _time(raw_at)
        rows.append((dt, {"at": raw_at if dt is not None else None, "what": what, "by": by}))

    timed_alerts = [(dt, a) for a in batch.alerts if (dt := _time(a.raised_at)) is not None]
    start = None
    if timed_alerts:
        first_dt, first = min(timed_alerts, key=lambda item: (item[0], item[1].alert_id))
        add(first.raised_at, f"最早有时间记录的告警 {first.alert_id} 上报", "a1_compress")
        # A missing timestamp could hide an earlier alarm; never assert a SLA.
        if len(timed_alerts) == len(batch.alerts):
            start = first_dt
    if len(timed_alerts) != len(batch.alerts) or not batch.alerts:
        gaps.append("数据不全：首条告警时间不可完整确认")

    if not trace:
        gaps.append("数据不全：轨迹缺失")
    seen: set[str] = set()
    missing_time = False
    notice_rows: list[dict] = []
    for i, item in enumerate(trace, 1):
        row = _mapping(item)
        agent = row.get("agent")
        if not isinstance(agent, str) or agent not in STAGES:
            gaps.append(f"轨迹第 {i} 步：agent 缺失或未知")
            continue
        seen.add(agent)
        verdict = row.get("verdict")
        if verdict not in ("ok", "degraded", "conflict", "escalate", "unknown", "error"):
            gaps.append(f"轨迹第 {i} 步：{agent} 判定缺失或无效")
        if verdict in ("error", "degraded", "unknown", "conflict", "escalate") or row.get("error"):
            gaps.append(f"轨迹第 {i} 步：{agent} {verdict or '判定缺失'}，待人工核对")
        if type(row.get("latency_ms")) is not int or row["latency_ms"] < 0:
            gaps.append(f"轨迹第 {i} 步：{agent} 耗时缺失或无效")
        raw_at = row.get("finished_at") or row.get("ended_at") or row.get("at")
        if agent == "a5_notice":
            notice_rows.append(row)
            raw_at = notice.get("draft_generated_at") or notice.get("generated_at") or raw_at
        if _time(raw_at) is None:
            missing_time = True
        if agent == "a4_rootcause":
            what = ("跨域并组环节：已记录 " + str(len(root["groups"])) + " 个根因组"
                    if isinstance(root.get("groups"), list) else "跨域并组环节：分组数据不全")
        elif agent == "a5_notice":
            level = notice.get("level")
            what = f"定级：{level}；通告草稿{'已存在' if notice.get('draft') else '缺失'}" if level in ("P1", "P2", "P3") else "定级：数据不全"
        else:
            what = STAGES[agent]
        add(raw_at, f"{what}（{verdict or '判定缺失'}，轨迹第 {i} 步）", agent)
    if missing_time:
        gaps.append("数据不全：执行轨迹缺少有效绝对时间；耗时毫秒不可代替告警时间")
    for agent in ("a1_compress", "a4_rootcause", "a5_notice"):
        if agent not in seen:
            gaps.append(f"轨迹缺口：{agent} 环节未留痕")
            add(None, f"{STAGES[agent]}：轨迹缺失，完成状态未知", agent)
    # Ordered known times first; undated trace rows retain source order without fabricated times.
    rows.sort(key=lambda item: (item[0] is None, item[0]))
    end = None
    if len(notice_rows) == 1 and notice_rows[0].get("verdict") == "ok" and notice.get("draft"):
        # Explicit source timestamp only. A5 completion counts as draft availability only
        # when the draft actually exists. Generic 'at' is a timeline timestamp, not a SLA end.
        row = notice_rows[0]
        fields = [notice.get("draft_generated_at"), notice.get("generated_at")]
        supplied = [_time(v) for v in fields if v is not None]
        if supplied:
            if all(v is not None for v in supplied) and len(set(supplied)) == 1:
                end = supplied[0]
            else:
                gaps.append("数据不全：A5 草稿时间无效或冲突")
        else:
            end = _time(row.get("finished_at") or row.get("ended_at"))
    return [row for _, row in rows], start, end


def _sla(notice: dict, start: datetime | None, end: datetime | None,
         gaps: list[str]) -> tuple[list[dict], str]:
    level = notice.get("level")
    config = _load_config("escalation.json", gaps)
    limits = {x.get("level"): x.get("sla_minutes") for x in _sequence(config.get("levels"))
              if isinstance(x, dict) and isinstance(x.get("level"), str)}
    limit = limits.get(level) if isinstance(level, str) else None
    if type(limit) is not int or limit <= 0:
        gaps.append("数据不全：A5 定级或 SLA 门限缺失")
        return [], "SLA 无法判定（数据不全：等级/门限）"
    declared = notice.get("sla_minutes")
    if declared is not None and (type(declared) is not int or declared != limit):
        gaps.append("数据不全：A5 SLA 门限与配置不一致")
        return [], "SLA 无法判定（数据不全：门限冲突）"
    if start is None or end is None or end < start:
        gaps.append("数据不全：SLA 首条告警或 A5 草稿可用时间缺失/倒序")
        return [], f"{level} SLA {limit} 分钟；无法判定（数据不全）"
    elapsed = (end - start).total_seconds()
    if elapsed > limit * 60:
        return [{"level": level, "sla_minutes": limit, "elapsed_seconds": elapsed,
                 "start_at": start.isoformat(), "end_at": end.isoformat()}], (
                     f"{level} SLA {limit} 分钟；实测 {elapsed:g} 秒，未达标")
    return [], f"{level} SLA {limit} 分钟；实测 {elapsed:g} 秒，达标"


def run(batch: AlertBatch) -> AgentResult:
    upstream = _mapping(batch.upstream)
    a1 = _mapping(upstream.get("a1_compress"))
    events = upstream.get("events")
    root = _mapping(upstream.get("a4_rootcause"))
    notice = _mapping(upstream.get("a5_notice"))
    trace = _sequence(upstream.get("trace"))
    gaps: list[str] = []
    ratio = _compression(batch, a1, events, gaps)
    _check_events(events, gaps)
    _check_topology(batch, gaps)
    recorded = {(row.get("agent"), row.get("scope")) for row in trace
                if isinstance(row, dict) and isinstance(row.get("agent"), str)
                and isinstance(row.get("scope"), str)}
    for item in _sequence(events):
        event = _mapping(item)
        event_id = event.get("event_id")
        if isinstance(event_id, str):
            for agent in sorted(EXPECTED_DOMAINS.get(str(event.get("domain")), set())):
                if (agent, event_id) not in recorded:
                    gaps.append(f"轨迹缺口：{event_id} 缺 {agent} 域研判记录")
    if not isinstance(root.get("groups"), list) or not isinstance(root.get("conflicts"), list):
        gaps.append("数据不全：A4 根因分组/冲突记录不完整")
    elif root["conflicts"]:
        gaps.append("A4 存在未裁定冲突，待会诊")
    if notice.get("level") not in ("P1", "P2", "P3") or not notice.get("draft"):
        gaps.append("数据不全：A5 定级或通告草稿缺失")
    timeline, start, end = _timeline(batch, trace, root, notice, gaps)
    breaches, note = _sla(notice, start, end, gaps)
    gaps = list(dict.fromkeys(gaps))
    if gaps:
        note += "；存在留痕缺口（数据不全或待人工核对）"
    evidence = ["压缩率取 A1 计数并核对事件卡，不重新执行规则",
                "SLA 只读配置与有明确出处的时间，不以运行耗时代替",
                "缺口逐项保留，不修改上游结论，不归责"]
    if ratio is not None:
        evidence.append(f"A1 原始告警 {a1['stats']['raw']} 条，事件卡 {a1['stats']['events']} 张")
    return AgentResult(
        agent=AGENT_ID,
        verdict="degraded" if gaps else ("escalate" if breaches else "ok"),
        confidence=0.0 if gaps else 1.0,
        evidence=evidence,
        data={"compression_ratio": ratio, "timeline": timeline, "sla_breaches": breaches,
              "gaps": gaps, "verdict_note": note},
        requires_human=bool(gaps or breaches),
    )
