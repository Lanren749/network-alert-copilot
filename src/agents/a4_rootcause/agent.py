"""A4 跨域根因关联 Agent —— 负责人：韩迪升（F25011522 / SCP-10101）

任务书：docs/tasks/03-handisheng-a4-rootcause.md
skill：cross-domain-rootcause（拓扑 + 时间窗 + 域结论一致性三者并组判定，冲突只登记不抹平）

职责边界：
1. 汇总各事件卡的域结论，只做「并组 / 拆组 / 登记冲突」，不重做域研判、不改别人的 conclusion；
2. 并组必须同时满足：拓扑父子关系成立 + 时间差 ≤ 600s + 两域结论不互相否定；
3. 两域各认本方根因 → 只登记 conflicts 并整单转人工会诊，绝不自动选一个抹平；
4. 噪声事件（rules 含 R0-未命中）永不入组；
5. 拓扑查不到网元 → verdict="degraded"，notes 指名缺哪个网元，不凭命名猜层级；
6. 只读：不产出任何处置动作（重启 / 断网 / 割接 / 倒换）。

拓扑与链路关系见 data/topology.json；时间窗等阈值集中在文件头部常量，改口径只改这里。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

from src.contracts import AgentResult, AlertBatch

AGENT_ID = "a4_rootcause"
SKILL = "cross-domain-rootcause"

ROOT = Path(__file__).resolve().parents[3]
TOPOLOGY_FILE = ROOT / "data" / "topology.json"

# 并组时间窗：同一根因的两张事件卡，首告警时间差不得超过该值（秒）
WINDOW_S = 600

# 本项目只认这两个专业域；其余（core 等）一律兜底转人工
BUSINESS_DOMAINS = ("wireless", "transport")
DOMAIN_ROUTE = {"a2_wireless": "wireless", "a3_transport": "transport"}
DOMAIN_ORDER = ("transport", "wireless")

# 噪声事件标记：压缩规则未命中的单条告警，永不参与并组
NOISE_RULE = "R0-未命中"

# 域结论「认本方根因」的措辞；含 DEFER_MARKERS 的结论视作已声明跨域边界，不算认本方
OWN_CLAIM = {
    "wireless": ("判定为无线侧原因", "疑似无线侧原因"),
    "transport": ("判定为传输侧原因", "疑似传输侧原因"),
}
DEFER_MARKERS = ("跨域嫌疑", "只报嫌疑", "仅报嫌疑", "不下跨域判断")

_cache: dict[str, Any] = {}


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _topology() -> dict[str, Any]:
    if "topology" not in _cache:
        _cache["topology"] = _read_json(TOPOLOGY_FILE) or {"links": {}, "parent_child": []}
    return _cache["topology"]


def _topo_index() -> dict[str, Any]:
    """拓扑索引：已知网元、子→父、链路端点、已知链路号。"""

    if "index" in _cache:
        return _cache["index"]

    topo = _topology()
    known: set[str] = set()
    parent_of: dict[str, str] = {}
    for row in topo.get("parent_child") or []:
        parent, child = row.get("parent"), row.get("child")
        if not parent or not child:
            continue
        known.update({parent, child})
        parent_of.setdefault(child, parent)

    link_ids: set[str] = set()
    for link_id, spec in (topo.get("links") or {}).items():
        link_ids.add(link_id)
        ends = {end.get("ne") for end in (spec or {}).get("ends") or [] if end.get("ne")}
        known.update(ends)

    _cache["index"] = {"known": known, "parent_of": parent_of, "link_ids": link_ids}
    return _cache["index"]


def _ts(value: Any) -> float | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except ValueError:
        return None


def _view(card: dict[str, Any], alerts_by_id: dict[str, Any]) -> dict[str, Any]:
    """把一张事件卡整理成关联判定用的视图（网元、专业域、首告警时间、域结论）。"""

    alert_ids = [str(x) for x in card.get("alert_ids") or []]
    alerts = [alerts_by_id[x] for x in alert_ids if x in alerts_by_id]

    nodes = {a.ne for a in alerts} or ({card["ne"]} if card.get("ne") and card.get("ne") != "multi" else set())
    node_domain = {a.ne: a.domain for a in alerts if a.domain in BUSINESS_DOMAINS}
    domains = set(node_domain.values())
    if not domains and card.get("domain") in BUSINESS_DOMAINS:
        domains = {card["domain"]}

    stamps = [t for t in (_ts(a.raised_at) for a in alerts) if t is not None]
    first_at = min(stamps) if stamps else _ts(card.get("raised_at"))

    judgements = [j for j in card.get("judgements") or [] if isinstance(j, dict)]
    usable = [
        j for j in judgements
        if j.get("verdict") in ("ok", "conflict")
        and j.get("agent") in DOMAIN_ROUTE
        and j.get("conclusion")
    ]
    data_gap = any(j.get("verdict") in ("degraded", "escalate") for j in judgements) or not usable

    rules = [str(r) for r in card.get("rules") or []]
    return {
        "event_id": str(card.get("event_id")),
        "nodes": nodes,
        "node_domain": node_domain,
        "domains": domains,
        "first_at": first_at,
        "judgements": judgements,
        "usable": usable,
        "data_gap": data_gap,
        "declared_parents": {a.ne: a.parent_ne for a in alerts if a.parent_ne},
        "declared_links": {a.link_id for a in alerts if a.link_id},
        "rules": rules,
        "noise": NOISE_RULE in rules or bool(card.get("unmatched")),
    }


def _topology_gaps(views: list[dict[str, Any]], index: dict[str, Any]) -> list[str]:
    """查不出来的拓扑关系；查不到就报缺口，绝不凭网元命名猜层级。"""

    known: set[str] = index["known"]
    parent_of: dict[str, str] = index["parent_of"]
    gaps: list[str] = []
    for view in views:
        for ne, parent in sorted(view["declared_parents"].items()):
            if parent not in known:
                gaps.append(f"{parent}（{view['event_id']} 里 {ne} 声明的上级网元，data/topology.json 无此网元）")
        for link_id in sorted(view["declared_links"]):
            if link_id not in index["link_ids"]:
                gaps.append(f"{link_id}（{view['event_id']} 声明的链路，data/topology.json 无此链路）")
        if len(view["domains"]) > 1:
            for ne in sorted(view["nodes"]):
                if ne in known or ne in parent_of or ne in view["declared_parents"]:
                    continue
                if ne in view["declared_parents"].values():
                    continue
                gaps.append(
                    f"{ne}（{view['event_id']} 的跨域网元，data/topology.json 无此网元，无法确认父子关系）"
                )
    return list(dict.fromkeys(gaps))


def _merged_parent_of(*views: dict[str, Any]) -> dict[str, str]:
    parent_of = dict(_topo_index()["parent_of"])
    for view in views:
        for child, parent in view["declared_parents"].items():
            parent_of.setdefault(child, parent)
    return parent_of


def _relation(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any] | None:
    """两张事件卡之间的拓扑关系；优先级 父子 > 同挂同一父网元。"""

    parent_of = _merged_parent_of(a, b)
    for left, right in ((a, b), (b, a)):
        for parent in sorted(left["nodes"]):
            for child in sorted(right["nodes"]):
                if parent != child and parent_of.get(child) == parent:
                    source = "topology.parent_child" if _topo_index()["parent_of"].get(child) == parent \
                        else "alert.parent_ne"
                    return {"parent": parent, "child": child, "source": source, "upstream": parent}

    for parent in sorted({parent_of[ne] for ne in (a["nodes"] | b["nodes"]) if ne in parent_of}):
        left_children = sorted(ne for ne in a["nodes"] if parent_of.get(ne) == parent)
        right_children = sorted(ne for ne in b["nodes"] if parent_of.get(ne) == parent)
        if left_children and right_children:
            return {
                "parent": parent,
                "child": left_children[0],
                "child_peer": right_children[0],
                "source": "topology.shared_parent",
                "upstream": parent,
            }
    return None


def _internal_relation(view: dict[str, Any]) -> dict[str, Any] | None:
    """单张事件卡内部的父子关系（mixed 事件卡用）。"""

    parent_of = _merged_parent_of(view)
    for child in sorted(view["nodes"]):
        parent = parent_of.get(child)
        if parent and parent in view["nodes"]:
            source = "topology.parent_child" if _topo_index()["parent_of"].get(child) == parent \
                else "alert.parent_ne"
            return {"parent": parent, "child": child, "source": source, "upstream": parent}
    return None


def _claims_own(judgement: dict[str, Any]) -> bool:
    """该域结论是否「认本方为根因」；已声明跨域嫌疑/不下跨域判断的不算。"""

    domain = DOMAIN_ROUTE.get(str(judgement.get("agent")))
    text = str(judgement.get("conclusion") or "")
    if not domain or not text:
        return False
    if any(marker in text for marker in DEFER_MARKERS):
        return False
    return any(marker in text for marker in OWN_CLAIM[domain])


def _contradiction(left: list[dict[str, Any]], right: list[dict[str, Any]]) -> tuple[str, str] | None:
    """两组域结论是否互相否定；返回 (无线侧结论, 传输侧结论)，不是真矛盾就返回 None。"""

    claims: dict[str, dict[str, Any]] = {}
    for judgement in list(left) + list(right):
        if _claims_own(judgement):
            claims.setdefault(DOMAIN_ROUTE[str(judgement["agent"])], judgement)
    if "wireless" in claims and "transport" in claims:
        return (
            str(claims["wireless"].get("conclusion") or ""),
            str(claims["transport"].get("conclusion") or ""),
        )
    return None


def _relation_text(relation: dict[str, Any]) -> str:
    if relation["source"] == "topology.shared_parent":
        return f"{relation['child']} 与 {relation['child_peer']} 同挂 {relation['parent']}"
    return f"{relation['child']} 挂在 {relation['parent']} 下"


def _brief(text: str, limit: int = 48) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit] + "…"


def _domain_of_node(view: dict[str, Any], ne: str) -> str:
    return view["node_domain"].get(ne) or (sorted(view["domains"], key=DOMAIN_ORDER.index)[0]
                                           if view["domains"] else "未知域")


def _union_find(views: list[dict[str, Any]], edges: list[dict[str, Any]]) -> list[list[str]]:
    parent = {view["event_id"]: view["event_id"] for view in views}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for edge in edges:
        left, right = find(edge["a"]), find(edge["b"])
        if left != right:
            parent[right] = left

    buckets: dict[str, list[str]] = {}
    for view in views:
        buckets.setdefault(find(view["event_id"]), []).append(view["event_id"])
    return list(buckets.values())


def _compose_group(
    members: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    seq: int,
) -> dict[str, Any]:
    """把一组事件卡写成一个根因组：跨域组显式标出，各域原结论逐条保留。"""

    ordered = sorted(members, key=lambda v: (v["first_at"] or 0.0, v["event_id"]))
    domains = sorted({d for view in ordered for d in view["domains"]}, key=DOMAIN_ORDER.index)
    cross = len(domains) > 1
    by_id = {view["event_id"]: view for view in ordered}

    relation: dict[str, Any] | None = edges[0]["relation"] if edges else None
    dt: int | None = edges[0]["dt"] if edges else None
    internal = False
    if cross and relation is None and len(ordered) == 1:
        internal_relation = _internal_relation(ordered[0])
        if internal_relation:
            relation, dt, internal = internal_relation, 0, True

    nodes: list[str] = []
    if relation:
        for ne in (relation.get("parent"), relation.get("child"), relation.get("child_peer")):
            if ne and ne not in nodes:
                nodes.append(ne)
    for view in ordered:
        for ne in sorted(view["nodes"]):
            if ne not in nodes:
                nodes.append(ne)
    if not cross:
        nodes = sorted(nodes)

    basis = [
        f"{edge['a']} 与 {edge['b']}：{_relation_text(edge['relation'])}，首告警时间差 {edge['dt']}s ≤ {WINDOW_S}s"
        for edge in edges
    ]

    if cross and relation:
        up_domain = _domain_of_node(by_id.get(edges[0]["a"], ordered[0]) if edges else ordered[0],
                                    relation["parent"])
        down_view = by_id.get(edges[0]["b"], ordered[0]) if edges else ordered[0]
        down_domain = _domain_of_node(down_view, relation["child"])
        if relation["source"] == "topology.shared_parent":
            conclusion = (
                f"{up_domain} 侧 {relation['child']} 与 {down_domain} 侧 {relation['child_peer']} "
                f"同挂 {relation['parent']}，拓扑关系成立且 {dt}s 在时间窗内，判为同一根因（跨域）"
            )
        elif edges:
            conclusion = (
                f"{up_domain} 侧 {relation['parent']} 为上游，{down_domain} 侧 {relation['child']} 为受影响方，"
                f"拓扑父子关系成立且 {dt}s 在时间窗内，判为同一根因（跨域）"
            )
        else:
            conclusion = (
                f"{up_domain} 侧 {relation['parent']} 为上游，{down_domain} 侧 {relation['child']} 为受影响方，"
                f"同一事件卡内拓扑父子关系成立，判为同一根因（跨域）"
            )
    elif len(ordered[0]["usable"]) > 1:
        conclusion = (
            f"{ordered[0]['event_id']} 内 "
            + "、".join(f"{DOMAIN_ROUTE[str(j['agent'])]} 侧" for j in ordered[0]["usable"])
            + "结论一致方向，判为同一根因；各域原结论逐条保留于 domain_conclusions"
        )
    else:
        conclusion = str(ordered[0]["usable"][0].get("conclusion") or "")

    if not basis:
        basis.append(
            f"{ordered[0]['event_id']} 内部：{_relation_text(relation)}，同一事件卡内拓扑父子关系成立"
            if internal and relation
            else "无拓扑相关且时间窗内的跨域事件，按单事件成组"
        )

    confs = [float(j.get("confidence") or 0.0) for view in ordered for j in view["usable"]]
    return {
        "group_id": f"RC-{seq:02d}",
        "event_ids": [view["event_id"] for view in ordered],
        "nodes": nodes,
        "domain_span": domains,
        "conclusion": conclusion,
        "confidence": round(sum(confs) / len(confs), 2) if confs else 0.0,
        "cross_domain": cross,
        "basis": basis,
        "domain_conclusions": [
            {
                "event_id": view["event_id"],
                "agent": judgement.get("agent"),
                "verdict": judgement.get("verdict"),
                "confidence": judgement.get("confidence"),
                "conclusion": judgement.get("conclusion"),
            }
            for view in ordered
            for judgement in view["usable"]
        ],
    }


def _no_data(reason: str) -> AgentResult:
    return AgentResult(
        agent=AGENT_ID,
        verdict="unknown",
        confidence=0.0,
        evidence=[reason],
        data={"groups": [], "conflicts": [], "notes": [reason]},
        requires_human=True,
    )


def run(batch: AlertBatch) -> AgentResult:
    upstream = batch.upstream or {}
    cards = [c for c in (upstream.get("events") or []) if isinstance(c, dict)]
    if not cards:
        compressed = upstream.get("a1_compress") or {}
        cards = [c for c in (compressed.get("events") or []) if isinstance(c, dict)]
    if not cards:
        return _no_data("上游未提供事件卡（upstream.events / a1_compress.events 均为空），无法做跨域关联")

    alerts_by_id = {a.alert_id: a for a in batch.alerts}
    index = _topo_index()
    notes: list[str] = []

    noise: list[str] = []
    fallback: list[str] = []
    gaps_data: list[str] = []
    usable: list[dict[str, Any]] = []

    for card in cards:
        view = _view(card, alerts_by_id)
        if view["noise"]:
            noise.append(view["event_id"])
            continue
        if not view["domains"]:
            fallback.append(view["event_id"])
            notes.append(f"{view['event_id']} 不在无线/传输两个专业域内，转人工会诊，不并入任何根因组")
            continue
        if view["data_gap"]:
            gaps_data.append(view["event_id"])
            notes.append(f"{view['event_id']} 域结论数据不足（degraded/无可用结论），未并入任何根因组，待补采")
            continue
        usable.append(view)

    if noise:
        notes.append(
            f"噪声事件（{NOISE_RULE}）{len(noise)} 个不参与并组，单列保留：" + "、".join(noise)
        )

    topology_gaps = _topology_gaps(usable, index)
    for gap in topology_gaps:
        notes.append(f"拓扑缺口：{gap}；按 degraded 降级处理，不凭网元命名猜层级")

    conflicts: list[dict[str, Any]] = []

    # 1) 同一事件卡内两域各认本方根因 → 单事件冲突
    for view in usable:
        pair = _contradiction(view["usable"], [])
        if not pair:
            continue
        conflicts.append(
            {
                "conflict_id": f"CF-{len(conflicts) + 1:02d}",
                "event_ids": [view["event_id"]],
                "agents": ["a2_wireless", "a3_transport"],
                "reason": (
                    "同一事件卡内两域各认本方根因："
                    f"a2_wireless「{_brief(pair[0])}」/ a3_transport「{_brief(pair[1])}」"
                ),
                "relation": None,
                "time_delta_s": 0,
                "decision": "human",
            }
        )

    # 2) 跨事件两两判定：拓扑成立 + 时间窗内 + 结论不互否 → 并组；互否 → 只登记冲突
    edges: list[dict[str, Any]] = []
    conflict_ids = {eid for item in conflicts for eid in item["event_ids"]}
    for i in range(len(usable)):
        for j in range(i + 1, len(usable)):
            left, right = usable[i], usable[j]
            if len(left["domains"] | right["domains"]) < 2:
                continue
            relation = _relation(left, right)
            if relation is None:
                continue
            if left["first_at"] is None or right["first_at"] is None:
                notes.append(f"{left['event_id']} 与 {right['event_id']} 缺首告警时间，无法按时间窗判定，暂不并组")
                continue
            dt = abs(int(left["first_at"] - right["first_at"]))
            if dt > WINDOW_S:
                notes.append(
                    f"{left['event_id']} 与 {right['event_id']} 拓扑关系成立（{_relation_text(relation)}），"
                    f"但时间差 {dt}s 超过 {WINDOW_S}s 窗口，不并组"
                )
                continue
            pair = _contradiction(left["usable"], right["usable"])
            if pair:
                conflicts.append(
                    {
                        "conflict_id": f"CF-{len(conflicts) + 1:02d}",
                        "event_ids": [left["event_id"], right["event_id"]],
                        "agents": ["a2_wireless", "a3_transport"],
                        "reason": (
                            f"两域各认本方根因（{_relation_text(relation)}，时间差 {dt}s）："
                            f"a2_wireless「{_brief(pair[0], 40)}」/ a3_transport「{_brief(pair[1], 40)}」"
                        ),
                        "relation": relation,
                        "time_delta_s": dt,
                        "decision": "human",
                    }
                )
                conflict_ids.update({left["event_id"], right["event_id"]})
                continue
            edges.append({"a": left["event_id"], "b": right["event_id"], "relation": relation, "dt": dt})

    if conflicts:
        for item in conflicts:
            notes.append(
                f"{item['conflict_id']} 待人工会诊：{'、'.join(item['event_ids'])}；{item['reason']}；"
                "本环节只登记冲突，不选边、不并组"
            )
        notes.append(f"存在 {len(conflicts)} 条未裁定冲突，整单转人工会诊（decision=human）")
        edges = [e for e in edges if e["a"] not in conflict_ids and e["b"] not in conflict_ids]

    groups: list[dict[str, Any]] = []
    candidates = [v for v in usable if v["event_id"] not in conflict_ids]
    for members in _union_find(candidates, edges):
        views = [v for v in usable if v["event_id"] in members]
        group_edges = [e for e in edges if e["a"] in members and e["b"] in members]
        groups.append(_compose_group(views, group_edges, len(groups) + 1))

    for group in groups:
        if group["cross_domain"]:
            notes.append(
                f"{group['group_id']} 为跨域根因组：{'、'.join(group['event_ids'])}；"
                f"domain_span={','.join(group['domain_span'])}；{'；'.join(group['basis'])}"
            )

    if conflicts:
        verdict, requires_human, confidence = "conflict", True, 0.5
    elif topology_gaps:
        verdict, requires_human, confidence = "degraded", True, 0.4
    else:
        confs = [float(g["confidence"]) for g in groups if g.get("confidence")]
        verdict, requires_human = "ok", False
        confidence = round(sum(confs) / len(confs), 2) if confs else 0.35

    cross_groups = [g for g in groups if g["cross_domain"]]
    evidence = [
        f"{SKILL}：汇总 {len(cards)} 张事件卡，参与关联 {len(usable)} 张，噪声 {len(noise)} 张，"
        f"兜底会诊 {len(fallback)} 张，数据不足 {len(gaps_data)} 张"
    ]
    evidence += [
        f"{g['group_id']} 跨域并组：{'、'.join(g['event_ids'])}（{'、'.join(g['nodes'])}，"
        f"domain_span={'、'.join(g['domain_span'])}）"
        for g in cross_groups
    ]
    if conflicts:
        evidence.append(
            f"冲突登记 {len(conflicts)} 条："
            + "；".join(f"{c['conflict_id']}={'、'.join(c['event_ids'])}" for c in conflicts)
            + "（待人工会诊，未并组）"
        )
    if topology_gaps:
        evidence.append(f"拓扑缺口 {len(topology_gaps)} 处：" + "；".join(topology_gaps[:3]))
    if noise:
        evidence.append(f"噪声事件不入组：{'、'.join(noise[:5])}（共 {len(noise)} 个）")

    return AgentResult(
        agent=AGENT_ID,
        verdict=verdict,
        confidence=confidence,
        evidence=evidence,
        data={"groups": groups, "conflicts": conflicts, "notes": notes},
        requires_human=requires_human,
        handoff="a5_notice" if verdict == "ok" else None,
    )
