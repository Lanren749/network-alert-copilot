"""层级式编排底座：压缩 → 分域研判 → 跨域关联 → 升级通告 → 复盘留痕。

职责边界（组长维护，成员不要改）：
1. L1 压缩：整批告警交给 A1，产出事件卡；压缩规则未命中的单条必须保留；
2. L2 分域：按事件卡的专业域分派，wireless→A2、transport→A3、mixed→两个都研判；
3. 兜底：core 域或域为空的事件不进任何专业域，直接标会诊；
4. L3 关联：A4 汇总各域结论，判同一根因、记冲突；
5. L4 通告：A5 定级、给升级路径、出通告草稿（草稿永不自动发送）；
6. L5 复盘：A6 出时间线与压缩前后计数；
7. 治理：所有处置动作（断网、重启、割接、发通告）人工执行，编排层不给自动执行入口。

编排层只认这些 verdict 语义：
    ok        → 结论可用
    degraded  → 数据缺失，标记需采集
    conflict  → 域间冲突，需会诊
    escalate  → 需升级人工
    unknown   → 兜底
    error     → 该环节失败，整单转人工
"""

from __future__ import annotations

import signal
import threading
import time
from typing import Any, Callable

from src.contracts import SEVERITY_ORDER, AgentResult, AlertBatch, validate_result
from src.orchestration import registry

# 域 → 承接的 agent；mixed 由两个专业域同时研判，最后交给 A4 关联
DOMAIN_ROUTE: dict[str, list[str]] = {
    "wireless": ["a2_wireless"],
    "transport": ["a3_transport"],
    "mixed": ["a2_wireless", "a3_transport"],
}

# 需要人工会诊的 verdict
HUMAN_VERDICTS = {"degraded", "conflict", "escalate", "unknown"}

DEFAULT_BUDGET_S = 2.0


class _Timeout(Exception):
    pass


def _raise_timeout(signum, frame):  # noqa: ANN001 - signal 回调签名固定
    raise _Timeout()


def _can_guard_timeout() -> bool:
    """信号计时只能在主线程的主解释器里用；Web 线程里跑同一链路时降级为不设超时。

    降级只影响「超预算」这一道保险，agent 异常、契约校验、留痕都照旧。
    """

    return hasattr(signal, "SIGALRM") and threading.current_thread() is threading.main_thread()


def _call(
    name: str,
    batch: AlertBatch,
    agents: dict[str, Callable[..., Any]],
    trace: list[dict],
    budget_s: float,
    *,
    scope: str = "",
) -> AgentResult:
    """调一个 agent：超时预算、异常兜底、契约校验、耗时留痕。"""

    fn = agents.get(name)
    if fn is None:
        result = AgentResult(agent=name, verdict="error", error=f"agent 未注册：{name}")
        trace.append(_trace_row(trace, name, result, 0, scope))
        return result

    started = time.perf_counter()
    guarded = _can_guard_timeout()
    old_handler = signal.getsignal(signal.SIGALRM) if guarded else None
    try:
        if guarded:
            signal.signal(signal.SIGALRM, _raise_timeout)
            signal.setitimer(signal.ITIMER_REAL, budget_s)
        result = fn(batch)
    except _Timeout:
        result = AgentResult(agent=name, verdict="error", error=f"超预算 {budget_s}s")
    except Exception as exc:  # noqa: BLE001 - 单点失败不拖垮整批
        result = AgentResult(agent=name, verdict="error", error=f"{type(exc).__name__}: {exc}")
    finally:
        if guarded:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old_handler)

    result.latency_ms = int((time.perf_counter() - started) * 1000)

    problems = validate_result(result)
    if problems:
        result = AgentResult(
            agent=name,
            verdict="error",
            error="契约违规：" + "；".join(problems),
            latency_ms=result.latency_ms,
        )

    trace.append(_trace_row(trace, name, result, result.latency_ms, scope))
    return result


def _trace_row(trace: list[dict], name: str, result: AgentResult, latency_ms: int, scope: str) -> dict:
    return {
        "step": len(trace) + 1,
        "layer": _layer_of(name),
        "agent": name,
        "owner": registry.AGENT_OWNERS.get(name, "未登记"),
        "scope": scope,
        "verdict": result.verdict,
        "confidence": round(float(result.confidence), 3),
        "requires_human": bool(result.requires_human),
        "error": result.error,
        "latency_ms": latency_ms,
    }


def _layer_of(name: str) -> str:
    return {
        "a1_compress": "L1-压缩",
        "a2_wireless": "L2-域研判",
        "a3_transport": "L2-域研判",
        "a4_rootcause": "L3-关联",
        "a5_notice": "L4-通告",
        "a6_review": "L5-复盘",
    }.get(name, "未知层")


def _event_summary(event: dict) -> dict:
    return {
        "event_id": event.get("event_id"),
        "ne": event.get("ne"),
        "domain": event.get("domain"),
        "severity": event.get("severity"),
        "alert_ids": event.get("alert_ids", []),
        "alert_count": len(event.get("alert_ids", [])),
        "rules": event.get("rules", []),
        "storm": bool(event.get("storm")),
        "judgements": event.get("judgements", []),
    }


def run_batch(
    batch: AlertBatch,
    *,
    agents: dict[str, Callable[..., Any]] | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
) -> dict[str, Any]:
    """跑一个批次的完整处置链，返回可直接展示的报告。"""

    agents = agents or registry.AGENTS
    trace: list[dict] = []
    reasons: list[str] = []
    events: list[dict] = []

    # L1 压缩
    compressed = _call("a1_compress", batch, agents, trace, budget_s, scope=batch.batch_id)
    if compressed.verdict == "error":
        return _report(batch, trace, [], compressed=compressed.to_dict(), requires_human=True,
                       reasons=[f"压缩环节失败：{compressed.error}"], reasons_extra=None)

    raw_events = list(compressed.data.get("events", []))
    if not raw_events:
        return _report(batch, trace, [], compressed=compressed.to_dict(), requires_human=True,
                       reasons=["压缩后没有任何事件卡，需人工确认告警是否为空"])

    # L2 分域研判
    fallback_events: list[str] = []
    for event in raw_events:
        domain = event.get("domain")
        targets = DOMAIN_ROUTE.get(str(domain))
        judgements: list[dict] = []
        if not targets:
            fallback_events.append(str(event.get("event_id")))
            event["judgements"] = [
                {
                    "agent": None,
                    "verdict": "unknown",
                    "confidence": 0.0,
                    "conclusion": f"域 {domain} 不在无线/传输两个专业域内，转人工会诊",
                }
            ]
            events.append(event)
            continue

        for name in targets:
            ctx = batch.with_upstream(a1_compress=compressed.data, event=event)
            result = _call(name, ctx, agents, trace, budget_s, scope=str(event.get("event_id")))
            judgements.append(
                {
                    "agent": name,
                    "verdict": result.verdict,
                    "confidence": round(float(result.confidence), 3),
                    "conclusion": result.data.get("conclusion"),
                }
            )
            if result.verdict in HUMAN_VERDICTS:
                reasons.append(f"{event.get('event_id')} 的 {name} 结论为 {result.verdict}")
        event["judgements"] = judgements
        events.append(event)

    if fallback_events:
        reasons.append("兜底事件：" + "、".join(fallback_events) + "（核心域/无法分域）")

    # L3 跨域根因关联
    related = _call(
        "a4_rootcause",
        batch.with_upstream(a1_compress=compressed.data, events=events),
        agents,
        trace,
        budget_s,
        scope="batch",
    )
    if related.verdict == "error":
        reasons.append(f"根因关联失败：{related.error}")
    conflicts = list(related.data.get("conflicts", []))
    if conflicts or related.verdict == "conflict":
        reasons.append("存在未裁定的域间冲突，需人工会诊")

    # L4 升级与通告
    notice = _call(
        "a5_notice",
        batch.with_upstream(a1_compress=compressed.data, events=events, a4_rootcause=related.data),
        agents,
        trace,
        budget_s,
        scope="batch",
    )
    if notice.verdict == "error":
        reasons.append(f"通告环节失败：{notice.error}")

    # L5 复盘与留痕
    review = _call(
        "a6_review",
        batch.with_upstream(
            a1_compress=compressed.data,
            events=events,
            a4_rootcause=related.data,
            a5_notice=notice.data,
            trace=trace,
        ),
        agents,
        trace,
        budget_s,
        scope="batch",
    )
    if review.verdict == "error":
        reasons.append(f"复盘环节失败：{review.error}")

    requires_human = bool(
        reasons
        or any(row["verdict"] == "error" for row in trace)
        or any(row["requires_human"] for row in trace)
    )

    return _report(
        batch,
        trace,
        events,
        compressed=compressed.to_dict(),
        related=related.to_dict(),
        notice=notice.to_dict(),
        review=review.to_dict(),
        requires_human=requires_human,
        reasons=reasons,
    )


def _report(
    batch: AlertBatch,
    trace: list[dict],
    events: list[dict],
    *,
    compressed: dict,
    requires_human: bool,
    reasons: list[str],
    reasons_extra: Any = None,
    related: dict | None = None,
    notice: dict | None = None,
    review: dict | None = None,
) -> dict[str, Any]:
    """把各层结论拼成报告。字段名固定，前端与文档都按这个来。"""

    related = related or {}
    notice = notice or {}
    review = review or {}
    stats = dict(compressed.get("data", {}).get("stats", {}))

    severity_rank = [e.get("severity") for e in events if e.get("severity") in SEVERITY_ORDER]
    top_severity = min(severity_rank, key=lambda s: SEVERITY_ORDER[s]) if severity_rank else None

    return {
        "batch_id": batch.batch_id,
        "window": {"start": batch.window_start, "end": batch.window_end},
        "decision": "human" if requires_human else "auto",
        "reasons": reasons,
        "raw_alerts": stats.get("raw", len(batch.alerts)),
        "event_count": stats.get("events", len(events)),
        "suppressed": stats.get("suppressed", 0),
        "unmatched_kept": stats.get("unmatched_kept", 0),
        "storm_events": stats.get("storm_events", 0),
        "top_severity": top_severity,
        "events": [_event_summary(e) for e in events],
        "root_causes": related.get("data", {}).get("groups", []),
        "conflicts": related.get("data", {}).get("conflicts", []),
        "escalation": {
            "level": notice.get("data", {}).get("level"),
            "path": notice.get("data", {}).get("path", []),
            "notify": notice.get("data", {}).get("notify", []),
        },
        "notice_draft": notice.get("data", {}).get("draft"),
        "review": review.get("data", {}),
        # 所有处置动作与对外通告都必须人工执行
        "action_gate": "human",
        "requires_human": requires_human,
        "trace": trace,
    }
