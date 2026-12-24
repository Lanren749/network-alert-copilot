"""A2 无线域研判 Agent —— 负责人：刘俊良（F25011528 / liulian1666）

任务书：docs/tasks/01-liujunliang-a2-wireless.md
skill：wireless-diagnosis

职责：拿到一张事件卡，只看无线侧指标（驻波比/发射功率/小区退服/时钟同步/温度），
判断事件是否由无线侧原因引起，给出结论与逐条可复核依据。

硬边界（不许违反）：
- 关键指标缺失 → verdict=degraded，data["needs_collect"] 列出要补的指标，不猜；
- 怀疑跨域（文本/拓扑/混入其他域告警）→ verdict=conflict，conclusion 注明“仅无线侧”；
- mixed 事件卡只对无线侧告警下结论，不评论传输/核心网成因；
- 同一事件卡里重复告警按 (ne, alarm_code) 去重取极值，不重复计权；
- 门限全部放在 data/wireless_thresholds.json，不写死在代码里。
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a2_wireless"
THRESHOLD_PATH = Path(__file__).resolve().parents[3] / "data" / "wireless_thresholds.json"
SCOPE_NOTE = "（仅无线侧）"

# 告警门限比较符：出现即告警；预警门限同规则但优先级低
_ALARM_CHECKS = (("alarm_lte", "≤"), ("alarm_lt", "<"), ("alarm_gt", ">"))
_WARN_CHECKS = (("warn_lt", "<"), ("warn_gt", ">"))
_OPS = {
    "<": lambda v, t: v < t,
    ">": lambda v, t: v > t,
    "≤": lambda v, t: v <= t,
}


@lru_cache(maxsize=1)
def load_thresholds() -> dict:
    """读门限表；文件缺失或非法时直接抛错（宁可 error 也不静默猜门限）。"""
    return json.loads(THRESHOLD_PATH.read_text(encoding="utf-8"))


def _num(value) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _metric_value(alert, spec: dict, metrics: dict) -> float | None:
    """按告警码规格从 kpi 提取指标值；功率类按标称功率折算成偏离 dB。"""
    raw = _num(alert.kpi.get(spec["kpi_key"]))
    if raw is None:
        return None
    m = metrics[spec["metric"]]
    if "nominal_dbm" in m:
        return abs(m["nominal_dbm"] - raw)
    return raw


def _state_of(value: float, m: dict):
    """返回 (state, op, thr)；state ∈ alarm / warning / normal。"""
    for key, op in _ALARM_CHECKS:
        if key in m and _OPS[op](value, m[key]):
            return "alarm", op, m[key]
    for key, op in _WARN_CHECKS:
        if key in m and _OPS[op](value, m[key]):
            return "warning", op, m[key]
    return "normal", None, None


def _fmt(value: float) -> str:
    return f"{value:g}"


def run(batch: AlertBatch) -> AgentResult:
    th = load_thresholds()
    metrics = th["metrics"]
    codes = th["alarm_codes"]
    keywords = th.get("cross_domain_keywords", [])

    event = batch.upstream.get("event") or {}
    alert_ids = {str(x) for x in event.get("alert_ids", [])}
    if not alert_ids:
        return AgentResult(
            agent=AGENT_ID,
            verdict="unknown",
            confidence=0.0,
            evidence=["上游未提供事件卡，无法研判"],
            data={
                "domain": "wireless",
                "conclusion": "缺少事件卡，无法给出无线侧结论" + SCOPE_NOTE,
                "basis": [],
                "needs_collect": ["事件卡 event（应由 a1_compress 提供）"],
                "cross_domain_hint": None,
            },
        )

    mine = [a for a in batch.alerts if a.alert_id in alert_ids]
    wireless = [a for a in mine if a.domain == "wireless"]
    others = [a for a in mine if a.domain != "wireless"]

    basis: list[str] = []          # 每条都能被值班员复核
    needs: list[str] = []          # 待采集项
    notes: list[str] = []          # 非指标类说明
    hints: list[str] = []          # 跨域嫌疑
    fault_rows: list[dict] = []    # 命中 alarm/warning 的指标行

    # ---- 失败模式 3：重复告警按 (ne, alarm_code) 去重，不重复计权 ----
    groups: dict[tuple[str, str], list] = {}
    for a in wireless:
        groups.setdefault((a.ne, a.alarm_code), []).append(a)

    unknown_codes: list[str] = []
    for (ne, code), members in groups.items():
        spec = codes.get(code)
        if spec is None:
            unknown_codes.append(code)
            continue
        if spec.get("benign"):
            notes.append(f"{code}（{spec.get('desc', '')}）为正常行为类告警，不计入故障证据")
            continue
        if spec.get("management"):
            notes.append(f"{code}（{spec.get('desc', '')}）属管理面事件，不在射频指标研判范围")
            continue
        if spec.get("cross_domain"):
            hints.append(f"{code} 属{spec['cross_domain']}域告警，无线侧不研判其成因")
            if "metric" not in spec:  # 纯跨域告警码（如蓄电池）没有本域指标，直接跳过
                continue
        m = metrics.get(spec["metric"])
        if m is None:
            unknown_codes.append(code)
            continue

        values = [v for v in (_metric_value(a, spec, metrics) for a in members) if v is not None]
        if not values:
            needs.append(f"{m.get('label', spec['metric'])}（kpi.{spec['kpi_key']}）@ {ne}，{len(members)} 条 {code} 告警均未携带")
            continue

        want_max = "alarm_gt" in m or "warn_gt" in m
        value = max(values) if want_max else min(values)
        state, op, thr = _state_of(value, m)
        dup = "" if len(values) == 1 else f" · {len(values)}条重复上报取{'最大' if want_max else '最小'}值"
        if op:
            row = f"{spec['metric']} {_fmt(value)} {op} {_fmt(thr)}（{ne} · {code}{dup}）"
        else:
            row = f"{spec['metric']} {_fmt(value)} 未越门限（{ne} · {code}{dup}）"
        basis.append(row)
        if state == "normal":
            notes.append(row + "，告警码与 KPI 不一致，需复核时间对齐/数据源")
        else:
            fault_rows.append({"row": row, "state": state, "metric": spec["metric"], "label": m.get("label", spec["metric"])})

    # ---- 跨域嫌疑：告警文本 / 拓扑父网元 / 混入其他域 ----
    for a in wireless:
        blob = " ".join(filter(None, [a.text, a.title, a.parent_ne or ""]))
        for kw in keywords:
            if kw in blob:
                hints.append(f"{a.alert_id} 文本/拓扑含“{kw}”，疑似跨域因素")
                break
    for a in others:
        if a.domain == "core":
            # ---- 失败模式 4：核心网告警混入 ----
            notes.append(f"核心网告警 {a.alert_id}（{a.alarm_code}）不在本域范围，交上层处理")
        else:
            hints.append(f"事件卡含 {a.domain} 域告警 {a.alert_id}（{a.alarm_code}），疑似上游/跨域因素")
    if unknown_codes:
        needs.append("告警码 " + "、".join(sorted(set(unknown_codes))) + " 无指标映射，需确认口径后补充门限表")
    hints = list(dict.fromkeys(hints))

    n_alarm = sum(1 for e in fault_rows if e["state"] == "alarm")
    n_warn = len(fault_rows) - n_alarm
    cross_suspect = bool(hints)
    oos_confirmed = any(e["metric"] == "active_users" and e["state"] == "alarm" for e in fault_rows)

    # ---- 判定优先级：跨域嫌疑 > 有指标证据 > 关键指标缺失 > 仅正常/不一致 ----
    if not wireless and others:
        verdict, confidence = "unknown", 0.0
        conclusion = "本事件卡无无线侧告警，无线侧不予结论" + SCOPE_NOTE
    elif cross_suspect:
        verdict = "conflict"
        confidence = min(0.7, 0.5 + 0.1 * n_alarm) if fault_rows else 0.4
        seen = "、".join(e["label"] for e in fault_rows) if fault_rows else "未发现无线侧越限指标"
        conclusion = (
            f"无线侧{'发现' if fault_rows else '未发现'}越限（{seen}），"
            f"但存在跨域嫌疑：{hints[0]}；本结论仅无线侧，不下跨域判断"
        )
    elif fault_rows:
        verdict = "ok"
        if n_alarm:
            confidence = min(0.92, 0.65 + 0.09 * n_alarm)
            conclusion = "判定为无线侧原因：" + "、".join(e["label"] for e in fault_rows if e["state"] == "alarm") + "越限"
            if oos_confirmed:
                conclusion += "，小区退服有 active_users=0 佐证"
        else:
            confidence = min(0.6, 0.4 + 0.05 * n_warn)
            conclusion = "疑似无线侧原因（仅预警级越限，未达告警门限）：" + "、".join(e["label"] for e in fault_rows)
        if needs:
            conclusion += "；另需补采：" + "、".join(needs)
        conclusion += SCOPE_NOTE
    elif needs:
        # ---- 失败模式 1：只有告警码没 KPI ----
        verdict, confidence = "degraded", 0.2
        conclusion = "关键无线指标缺失（" + "、".join(needs) + "），证据不足不予猜测，请补采后重新研判" + SCOPE_NOTE
    elif notes:
        verdict, confidence = "ok", 0.85 if any("正常行为" in n for n in notes) else 0.35
        conclusion = "无线侧未见越限：" + notes[0] + SCOPE_NOTE
    else:
        verdict, confidence = "unknown", 0.0
        conclusion = "无线侧无可用证据，转人工" + SCOPE_NOTE

    data = {
        "domain": "wireless",
        "conclusion": conclusion,
        "basis": basis,
        "needs_collect": needs,
        "cross_domain_hint": "；".join(hints) if hints else None,
        "notes": notes,
    }
    return AgentResult(
        agent=AGENT_ID,
        verdict=verdict,
        confidence=round(confidence, 2),
        evidence=basis + notes,
        data=data,
        handoff="a4_rootcause" if verdict == "conflict" else None,
    )
