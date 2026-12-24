"""A5 escalation-notice：按批定级，只生成供人工复核的草稿。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from src.contracts import SEVERITY_ORDER, AgentResult, AlertBatch

AGENT_ID = "a5_notice"
DATA = Path(__file__).resolve().parents[3] / "data"
CONFLICT = "初步判断，待会诊确认"
OUTAGES = {"小区退服", "小区退出服务", "链路中断", "业务中断"}
NODE_ID = re.compile(r"(?:gNB|OTN|CORE-MME)-[0-9]{1,8}")
# 只把明确的告警码、完整标题转成现象，不拼接上游自由文本或归因。
SYMPTOMS = {
    "W-CELL-OOS": "小区退出服务",
    "T-LINK-DOWN": "链路中断",
    "T-LOS": "信号丢失",
    "T-LINK-FLAP": "链路频繁闪断",
    "T-PROT-SWITCH": "保护倒换发生",
    "T-OTDR-DEGRADE": "收光功率劣化",
    "T-BER-HIGH": "误码率越限",
    "T-POWER-MODULE": "电源模块告警",
    "T-RECTIFIER-LOW": "整流模块输出偏低",
    "W-RRU-VSWR": "射频单元驻波比越限",
    "W-TX-POWER": "发射功率异常",
    "W-RRU-TEMP": "射频单元温度偏高",
    "W-BATTERY-LOW": "蓄电池电量低",
    "W-BTS-FAN-HIGH": "基站风扇转速过高",
    "W-BTS-TEMP-HIGH": "基站温度过高",
    "W-CLOCK-DEGRADE": "时钟源降级",
    "W-VSWR-MINOR": "驻波比轻微越限",
}
KNOWN_TITLES = OUTAGES | set(SYMPTOMS.values())
FORBIDDEN = re.compile(r"预计|保证|一定|尽快恢复|分钟(?:内|后)?恢复|已定位|推测|疑似|可能|[!！]")


@dataclass(frozen=True)
class Fact:
    severity: str
    ne: str | None
    at: str | None
    symptom: str
    aggregate: bool = False


def _facts(batch: AlertBatch, events: list[dict]) -> list[Fact]:
    alerts = {a.alert_id: a for a in batch.alerts}
    facts = []
    for event in events:
        # 先保留原始告警的时间、网元和现象三元组，不能把首告时间套在后续退服上。
        for key in event.get("alert_ids") or []:
            alert = alerts.get(key)
            if alert:
                title = alert.title if alert.title in KNOWN_TITLES else ""
                facts.append(Fact(alert.severity, alert.ne, alert.raised_at,
                                  SYMPTOMS.get(alert.alarm_code, title)))

        titles = event.get("titles") or []
        if isinstance(titles, str):
            titles = [titles]
        known = [t for t in titles if t in KNOWN_TITLES]
        code_title = SYMPTOMS.get(event.get("alarm_code"))
        if code_title:
            known.append(code_title)
        if event.get("service_interrupted") is True:
            symptom = "业务中断"
        else:
            symptom = max(known, key=lambda t: t in OUTAGES, default="")
        facts.append(Fact(event.get("severity"), event.get("ne"), event.get("raised_at"),
                          symptom, aggregate=True))
    return facts


def _select_level(highest: str, interrupted: bool) -> str:
    if highest == "critical" or interrupted:
        return "P1"
    return "P2" if highest == "major" else "P3"


def _policy(level: str) -> dict:
    config = json.loads((DATA / "escalation.json").read_text(encoding="utf-8"))
    rows = [row for row in config["levels"] if row["level"] == level]
    if len(rows) != 1:
        raise ValueError("升级等级配置缺失或重复")
    row = rows[0]
    if type(row["sla_minutes"]) is not int or row["sla_minutes"] <= 0:
        raise ValueError("SLA 门限无效")
    for key in ("path", "notify"):
        items = row[key]
        if not isinstance(items, list) or not items or not all(isinstance(s, str) and s.strip() for s in items):
            raise ValueError("升级路径或通知对象无效")
    return {key: row[key] for key in ("level", "sla_minutes", "path", "notify")}


def _template(level: str) -> str:
    source = (DATA / "notice_templates.md").read_text(encoding="utf-8")
    blocks = re.findall(rf"^## {level}\n+```text\n(.*?)\n```$", source, re.M | re.S)
    if len(blocks) != 1:
        raise ValueError("通告模板缺失或重复")
    return blocks[0]


def _observation(fact: Fact, pending: list[str]) -> str:
    try:
        if not fact.at or "T" not in fact.at:
            raise ValueError("缺少告警时分")
        when = datetime.fromisoformat(fact.at.replace("Z", "+00:00")).strftime("%m月%d日 %H:%M:%S")
    except ValueError:
        when = "时间待核实"
        pending.append("核实告警时间")
    node = fact.ne or ""
    if not NODE_ID.fullmatch(node):
        node = "网元编号待核实"
        pending.append("核实网元编号")
    symptom = (fact.symptom or "网络").removesuffix("告警") + "告警"
    if fact.aggregate:
        return f"{node}，首告{when}，事件卡含{symptom}"
    return f"{when}，{node} 记录到{symptom}"


def _check(draft: str) -> bool:
    return (120 <= len(draft) <= 200 and len(draft.splitlines()) == 3
            and not FORBIDDEN.search(re.sub(r"\s+", "", draft)))


def _draft(level: str, conflict: bool, observation: str, scope: str, pending: list[str]) -> str:
    prefix = (CONFLICT + "。") if conflict else ""
    prefix += f"【通告草稿·{level}】"
    draft = prefix + _template(level).format(observation=observation, scope=scope)
    if not _check(draft):
        # 不在原句上删词，避免留下“30 分钟恢复”等残句。整篇换成保守表述再检。
        pending.append("原模板未通过合规自检，已改写，请人工复核")
        draft = (
            f"{prefix}现象：{observation}。\n"
            f"影响：{scope}。告警范围不等同于业务影响范围，涉及的业务和用户数量待核实。\n"
            "进展：已完成本批事件的汇总与分级，现场处置情况待确认。下一步建议由专业维护组核对告警记录及业务状态。"
        )
        if not _check(draft):
            raise ValueError("改写后合规自检失败")
    return draft


def run(batch: AlertBatch) -> AgentResult:
    events = batch.upstream.get("events") or []
    root = batch.upstream.get("a4_rootcause") or {}
    pending = ["核实受影响业务、用户范围及现场处置记录", "由人工审核定级和是否对外发布"]
    if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
        return AgentResult(agent=AGENT_ID, verdict="error", error="事件卡格式无效",
                           data={"pending_confirmation": ["请人工复核事件卡"]})
    verdicts = {j.get("verdict") for e in events for j in e.get("judgements") or [] if isinstance(j, dict)}
    conflict = bool(root.get("conflicts")) or "conflict" in verdicts or root.get("verdict") == "conflict"
    if conflict:
        pending.insert(0, "域间冲突未裁定，待人工会诊确认")
    elif not isinstance(root.get("conflicts"), list):
        pending.append("根因关联记录不全，待人工核实冲突情况")
    if verdicts & {"unknown", "degraded", "error"}:
        pending.append("部分专业域研判不完整，待人工补充依据")
    try:
        facts = _facts(batch, events)
        if not facts or any(f.severity not in SEVERITY_ORDER for f in facts):
            raise ValueError("事件为空或严重度无效，无法可靠定级")
        highest = min((f.severity for f in facts), key=SEVERITY_ORDER.get)
        outages = [f for f in facts if f.symptom in OUTAGES]
        level = _select_level(highest, bool(outages))
        if (highest == "critical" or outages) and level != "P1":
            raise ValueError("critical 或中断事件低于 P1，定级失败")
        policy = _policy(level)
        # 同级优先展示原始记录，避免把压缩卡的首告时间误写成中断时间。
        focus = min(outages or facts, key=lambda f: (SEVERITY_ORDER[f.severity], f.aggregate))
        observation = _observation(focus, pending)
        nodes = {f.ne for f in facts if NODE_ID.fullmatch(f.ne or "")}
        scope = f"本批共 {len(events)} 张事件卡"
        if nodes:
            scope += f"，记录中可识别 {len(nodes)} 个网元编号"
        draft = _draft(level, conflict, observation, scope, pending)
    except (OSError, KeyError, ValueError, TypeError) as exc:
        return AgentResult(agent=AGENT_ID, verdict="error", error=str(exc),
                           data={"pending_confirmation": ["请人工复核定级和通告输入", *pending]})

    # 离线回放没有真实时钟：草稿成型时间取本批覆盖到的最新告警时间（有出处、可复核），
    # 供 A6 计算「首条告警 → 通告草稿可用」的 SLA 时长；不拿运行耗时冒充。
    stamps = sorted(a.raised_at for a in batch.alerts if a.raised_at)
    draft_generated_at = stamps[-1] if stamps else None

    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=1.0,
        evidence=[f"最高严重度：{highest}；中断类告警：{focus.symptom if outages else '未检出'}",
                  f"{level} 草稿 SLA：{policy['sla_minutes']} 分钟；合规自检通过",
                  f"草稿成型时间（本批最新告警）：{draft_generated_at or '数据不全'}"],
        data={**policy, "draft": draft, "draft_generated_at": draft_generated_at, "pending_confirmation": pending},
    )
