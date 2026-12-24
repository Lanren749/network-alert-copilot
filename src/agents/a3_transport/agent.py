"""A3 传输域研判 Agent —— 负责人：方帝斯（F25011202 / fangdisi070903-boop）

任务书：docs/tasks/02-fangdisi-a3-transport.md
skill：transport-diagnosis（传输侧光功率/误码/保护倒换研判，不跨域下结论）

职责边界：
1. 只看传输侧指标：收光功率、误码率、保护倒换、链路闪断；
2. 同一链路（link_id 相同）两端的告警只出一条结论，不重复计数；
3. 缺收光功率或误码 → verdict="degraded"，并在 needs_collect 列出要补的指标；
4. 保护倒换成功只说明业务已切至备用侧，不据此降低等级；
5. 怀疑跨域时 verdict="conflict"，cross_domain_hint 只填具体嫌疑网元，不断言因果；
6. 只读：不生成任何处置动作（重启 / 断网 / 割接 / 倒换指令一概不出）。

门限与告警码定义见 data/transport_thresholds.json，链路两端与父子关系见 data/topology.json。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.contracts import AgentResult, Alert, AlertBatch

AGENT_ID = "a3_transport"
SKILL = "transport-diagnosis"

ROOT = Path(__file__).resolve().parents[3]
THRESHOLD_FILE = ROOT / "data" / "transport_thresholds.json"
TOPOLOGY_FILE = ROOT / "data" / "topology.json"

# 指标别名：不同网管导出字段名不一致，统一映射到门限表里的键
METRIC_ALIASES: dict[str, tuple[str, ...]] = {
    "rx_power_dbm": ("rx_power_dbm", "rx_power", "rx_optical_dbm", "rx"),
    "ber": ("ber", "ber_value", "pre_fec_ber"),
    "switch_times": ("switch_times", "prot_switch_times", "prot_switch"),
    "flap_times": ("flap_times", "flap_count"),
}

SEVERITY_RANK = {"critical": 0, "major": 1, "minor": 2, "warning": 3}

# 门限文件缺失时的兜底值（与 data/transport_thresholds.json 保持一致）
FALLBACK_THRESHOLDS: dict[str, Any] = {
    "metrics": {
        "rx_power_dbm": {"warn": -15.0, "severe": -18.0},
        "ber": {"warn": 1e-06, "severe": 1e-05},
        "switch_times": {"warn": 1, "severe": 3},
        "flap_times": {"warn": 5, "severe": 10},
    },
    "codes": {},
}

FALLBACK_CODES: dict[str, dict[str, Any]] = {
    "T-LOS": {"title": "信号丢失", "requires": ["rx_power_dbm"], "base_severity": "critical", "family": "optical"},
    "T-OTDR-DEGRADE": {"title": "收光功率劣化", "metric": "rx_power_dbm", "requires": ["rx_power_dbm"],
                       "base_severity": "major", "family": "optical"},
    "T-OTDR-MINOR": {"title": "收光功率轻微告警", "metric": "rx_power_dbm", "requires": ["rx_power_dbm"],
                     "base_severity": "warning", "family": "optical"},
    "T-BER-HIGH": {"title": "误码率越限", "metric": "ber", "requires": ["ber"], "base_severity": "major", "family": "ber"},
    "T-PROT-SWITCH": {"title": "保护倒换发生", "metric": "switch_times", "requires": [],
                      "base_severity": "warning", "family": "protection"},
    "T-LINK-FLAP": {"title": "链路频繁闪断", "metric": "flap_times", "requires": [],
                    "base_severity": "major", "family": "link"},
}

_cache: dict[str, Any] = {}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _thresholds() -> dict[str, Any]:
    if "thresholds" not in _cache:
        _cache["thresholds"] = _read_json(THRESHOLD_FILE) or FALLBACK_THRESHOLDS
    return _cache["thresholds"]


def _topology() -> dict[str, Any]:
    if "topology" not in _cache:
        _cache["topology"] = _read_json(TOPOLOGY_FILE) or {"links": {}, "parent_child": []}
    return _cache["topology"]


def _code_spec(code: str) -> dict[str, Any]:
    codes = dict(FALLBACK_CODES)
    codes.update(_thresholds().get("codes") or {})
    return codes.get(code, {"title": code, "requires": [], "base_severity": "warning", "family": "unknown"})


def _num(kpi: dict[str, Any], metric: str) -> float | None:
    for key in METRIC_ALIASES.get(metric, (metric,)):
        if key in kpi and kpi[key] is not None:
            try:
                return float(kpi[key])
            except (TypeError, ValueError):
                return None
    return None


def _event_alerts(batch: AlertBatch) -> tuple[list[Alert], dict[str, Any]]:
    """取本事件卡内的告警；没有事件卡时（单测/直调）退回整批传输告警。"""

    event = (batch.upstream or {}).get("event") or {}
    ids = set(event.get("alert_ids") or [])
    if ids:
        return [a for a in batch.alerts if a.alert_id in ids], event
    return [a for a in batch.alerts if a.domain == "transport" or a.alarm_code.startswith("T-")], event


def _link_of(alerts: list[Alert]) -> tuple[str | None, str | None, str | None]:
    """返回 (link_id, 主用端网元, 备用端网元)。"""

    link_id = next((a.link_id for a in alerts if a.link_id), None)
    primary = next((a.ne for a in alerts if a.role == "primary"), None)
    backup = next((a.ne for a in alerts if a.role == "backup"), None)
    if not primary and link_id:
        for end in (_topology().get("links", {}).get(link_id, {}) or {}).get("ends", []):
            if end.get("role") == "primary":
                primary = end.get("ne")
            elif end.get("role") == "backup":
                backup = end.get("ne")
    return link_id, primary, backup


def _cross_domain_hint(alerts: list[Alert], transport_nes: set[str]) -> str | None:
    """只在本事件里同时出现无线告警时给嫌疑网元；优先取拓扑上有父子关系的那个。"""

    wireless = [a for a in alerts if a.domain == "wireless"]
    if not wireless:
        return None
    child_map = {row.get("child"): row.get("parent") for row in _topology().get("parent_child", [])}
    related = [
        a for a in wireless
        if a.parent_ne in transport_nes or child_map.get(a.ne) in transport_nes
    ]
    pool = related or wireless
    pool.sort(key=lambda a: SEVERITY_RANK.get(a.severity, 9))
    return pool[0].ne if pool else None


def _blank(reason: str) -> AgentResult:
    return AgentResult(
        agent=AGENT_ID,
        verdict="unknown",
        confidence=0.0,
        evidence=[reason],
        data={
            "domain": "transport",
            "conclusion": None,
            "basis": [],
            "cross_domain_hint": None,
            "needs_collect": [],
        },
        requires_human=True,
    )


def run(batch: AlertBatch) -> AgentResult:
    alerts, event = _event_alerts(batch)
    transport = [a for a in alerts if a.domain == "transport" or a.alarm_code.startswith("T-")]
    if not transport:
        return _blank("事件卡内没有传输域告警，本域不研判")

    th = _thresholds()["metrics"]
    codes = {a.alarm_code for a in transport}
    rx_values = [(a, _num(a.kpi, "rx_power_dbm")) for a in transport]
    ber_values = [(a, _num(a.kpi, "ber")) for a in transport]
    rx = [v for _, v in rx_values if v is not None]
    bers = [v for _, v in ber_values if v is not None]
    switch_times = max([_num(a.kpi, "switch_times") or 0 for a in transport] or [0])
    flap_times = max([_num(a.kpi, "flap_times") or 0 for a in transport] or [0])

    link_id, primary_ne, backup_ne = _link_of(transport)
    transport_nes = {a.ne for a in transport}
    hint = _cross_domain_hint(alerts, transport_nes)

    # 1) 缺指标：按告警码的 requires 逐项核对（只有 LOS 没有光功率是最常见的一种）
    required: list[str] = []
    for a in transport:
        for metric in _code_spec(a.alarm_code).get("requires", []):
            if metric not in required:
                required.append(metric)
    missing = [
        m for m in required
        if (m == "rx_power_dbm" and not rx) or (m == "ber" and not bers)
    ]
    needs_collect = [m for m in missing]

    # 2) 严重度：以告警自带级别为底，门限只会抬高不会压低；保护倒换不参与降级
    severity = min(
        (a.severity for a in transport if a.severity in SEVERITY_RANK),
        key=lambda s: SEVERITY_RANK[s],
        default="warning",
    )
    basis: list[str] = []
    elevated = severity

    if rx:
        low = min(rx)
        if low <= th["rx_power_dbm"]["severe"]:
            elevated = "critical"
            basis.append(f"收光功率 {low:.1f}dBm ≤ 严重门限 {th['rx_power_dbm']['severe']:.0f}dBm")
        elif low <= th["rx_power_dbm"]["warn"]:
            elevated = min([elevated, "major"], key=lambda s: SEVERITY_RANK[s])
            basis.append(f"收光功率 {low:.1f}dBm ≤ 告警门限 {th['rx_power_dbm']['warn']:.0f}dBm")
        else:
            basis.append(f"收光功率 {low:.1f}dBm 未越门限")

    if bers:
        high = max(bers)
        if high >= th["ber"]["severe"]:
            elevated = "critical"
            basis.append(f"误码率 {high:.1e} ≥ 严重门限 {th['ber']['severe']:.0e}")
        elif high >= th["ber"]["warn"]:
            elevated = min([elevated, "major"], key=lambda s: SEVERITY_RANK[s])
            basis.append(f"误码率 {high:.1e} ≥ 告警门限 {th['ber']['warn']:.0e}")

    if flap_times >= th["flap_times"]["severe"]:
        elevated = "critical"
        basis.append(f"链路闪断 {flap_times:.0f} 次 ≥ 严重门限 {th['flap_times']['severe']:.0f} 次")
    elif flap_times >= th["flap_times"]["warn"]:
        elevated = min([elevated, "major"], key=lambda s: SEVERITY_RANK[s])
        basis.append(f"链路闪断 {flap_times:.0f} 次 ≥ 告警门限 {th['flap_times']['warn']:.0f} 次")

    if switch_times >= th["switch_times"]["warn"]:
        basis.append(f"保护倒换 {switch_times:.0f} 次，业务已切至备用侧；倒换成功不降低等级")
    severity = min([severity, elevated], key=lambda s: SEVERITY_RANK[s])

    # 3) 同一链路两端只出一条结论
    merged_note = ""
    if link_id and primary_ne and backup_ne and len({a.ne for a in transport}) > 1:
        merged_note = f"链路 {link_id} 两端（{primary_ne} 主用 / {backup_ne} 备用）同报，按同链路口径只出一条结论"
        basis.append(merged_note)
    dup = len(transport) - len({(a.ne, a.alarm_code) for a in transport})
    if dup:
        basis.append(f"同网元同码重复上报 {dup} 条已合并，不重复计数")

    # 4) 结论：按主要现象拼一句域内判断，不写跨域因果
    facts: list[str] = []
    if "T-LOS" in codes:
        facts.append("链路信号丢失（T-LOS）")
    if "T-OTDR-DEGRADE" in codes or "T-OTDR-MINOR" in codes:
        facts.append("收光功率劣化")
    if "T-BER-HIGH" in codes:
        facts.append("误码率越限")
    if "T-LINK-FLAP" in codes:
        facts.append(f"链路闪断 {flap_times:.0f} 次")
    if "T-PROT-SWITCH" in codes or switch_times:
        facts.append(f"保护倒换 {switch_times:.0f} 次")
    others = [c for c in codes if _code_spec(c).get("family") not in {"optical", "ber", "protection", "link"}]
    if others:
        facts.append("设备与同步类告警（" + "、".join(sorted(_code_spec(c)["title"] for c in others)) + "）")
    if not facts:
        facts.append("传输侧告警：" + "、".join(sorted(codes)))

    where = f"OTN 网元 {'、'.join(sorted({a.ne for a in transport}))}"
    if link_id:
        where += f"，链路 {link_id}"
    conclusion = f"{where} 出现 {'、'.join(facts)}"
    if rx:
        conclusion += f"（最低收光功率 {min(rx):.1f}dBm）"
    if bers:
        conclusion += f"（最高误码率 {max(bers):.1e}）"

    # 5) verdict 判定：缺指标 → degraded；有跨域嫌疑 → conflict；两类同时成立时先说缺数据
    conclusion += "；判定为传输侧原因" if not missing else "；传输侧指标不全，暂不下最终判定"
    if switch_times:
        conclusion += "，保护倒换已生效但等级不因此下调"
    if hint and not missing:
        conclusion += f"；同事件存在无线告警 {hint}，只报嫌疑不断言因果"

    if missing:
        verdict, confidence = "degraded", 0.55
        conclusion += "，需先补采：" + "、".join(missing)
    elif hint:
        verdict, confidence = "conflict", 0.72
    else:
        verdict, confidence = "ok", (0.9 if (rx or bers or switch_times or flap_times) else 0.72)

    evidence = [f"{SKILL}：{len(transport)} 条传输告警，{len({a.ne for a in transport})} 个网元"]
    evidence.extend(basis[:4])
    if missing:
        evidence.append("缺指标：" + "、".join(missing) + "，按 degraded 处理")
    if hint:
        evidence.append(f"跨域嫌疑网元：{hint}（拓扑父子关系参考 data/topology.json）")

    return AgentResult(
        agent=AGENT_ID,
        verdict=verdict,
        confidence=confidence,
        evidence=evidence,
        data={
            "domain": "transport",
            "conclusion": conclusion,
            "basis": basis,
            "cross_domain_hint": hint,
            "needs_collect": needs_collect,
            "severity_hint": severity,
            "link_id": link_id,
            "alerts_seen": len(transport),
        },
        requires_human=verdict in {"degraded", "conflict", "unknown"},
        handoff="a4_rootcause" if verdict in {"conflict", "degraded"} else None,
    )
