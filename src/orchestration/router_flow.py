"""编排底座：路由器 + 人在回路。

职责边界（组长维护，成员不要改）：
1. 选路：按 A1 给出的 issue 类型查路由表；
2. 条件跳转：按各 agent 的 verdict / handoff 决定下一步；
3. 超时降级：单 agent 预算 2s，超时或抛错就记 error 并把整单标成待人工；
4. 留痕：每一步的输入、输出、耗时、是否要人签字都写进 trace，可回放。

编排层只认下面这些 verdict 语义：
    ok                → 继续
    needs_more_info   → 跳过去重，直接进追问链路
    duplicate         → 记下重复对象，继续
    escalate          → 升级，整单标记待人工
    unknown / error   → 兜底转人工，不再往下跑
"""

from __future__ import annotations

import signal
import time
from typing import Any, Callable

from src.contracts import AgentResult, TriageRequest, validate_result
from src.orchestration import registry

# 类型 → 默认链路
ROUTE_TABLE: dict[str, list[str]] = {
    "security": ["a4_security", "a5_label_owner", "a6_reply"],
    "bug": ["a2_evidence", "a3_duplicate", "a5_label_owner", "a6_reply"],
    "question": ["a2_evidence", "a3_duplicate", "a5_label_owner", "a6_reply"],
    "feature": ["a3_duplicate", "a5_label_owner", "a6_reply"],
    "docs": ["a5_label_owner", "a6_reply"],
}

# 类型置信度低于这个值就走兜底，不硬猜
CONFIDENCE_FLOOR = 0.40
DEFAULT_BUDGET_S = 2.0


class _Timeout(Exception):
    pass


def _call(
    name: str,
    req: TriageRequest,
    agents: dict[str, Callable[..., Any]],
    trace: list[dict],
    budget_s: float,
) -> AgentResult:
    """调用一个 agent：带超时预算、异常兜底、契约校验、耗时留痕。"""

    fn = agents.get(name)
    if fn is None:
        result = AgentResult(agent=name, verdict="error", error=f"agent 未注册：{name}")
        trace.append(_trace_row(trace, name, result, 0))
        return result

    started = time.perf_counter()
    old_handler = signal.getsignal(signal.SIGALRM)
    try:
        signal.signal(signal.SIGALRM, _raise_timeout)
        signal.setitimer(signal.ITIMER_REAL, budget_s)
        result = fn(req)
    except _Timeout:
        result = AgentResult(agent=name, verdict="error", error=f"超预算 {budget_s}s")
    except Exception as exc:  # noqa: BLE001 - 单点失败不能拖垮整条链
        result = AgentResult(agent=name, verdict="error", error=f"{type(exc).__name__}: {exc}")
    finally:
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

    trace.append(_trace_row(trace, name, result, result.latency_ms))
    return result


def _raise_timeout(signum, frame):  # noqa: ANN001 - signal 回调签名固定
    raise _Timeout()


def _trace_row(trace: list[dict], name: str, result: AgentResult, latency_ms: int) -> dict:
    return {
        "step": len(trace) + 1,
        "agent": name,
        "owner": registry.AGENT_OWNERS.get(name, "未登记"),
        "verdict": result.verdict,
        "confidence": round(float(result.confidence), 3),
        "requires_human": bool(result.requires_human),
        "error": result.error,
        "latency_ms": latency_ms,
    }


def _apply_conditional(name: str, result: AgentResult, queue: list[str]) -> list[str]:
    """条件跳转：只在这里改链路，别在 agent 里偷偷决定顺序。"""

    if result.handoff:
        target = result.handoff
        if target in queue:
            return queue[queue.index(target):]
        return [target] + queue

    if name == "a2_evidence" and result.verdict == "needs_more_info":
        # 证据不足时先去追问，去重没有意义
        return [q for q in queue if q != "a3_duplicate"]

    return queue


def run_triage(
    req: TriageRequest,
    *,
    agents: dict[str, Callable[..., Any]] | None = None,
    budget_s: float = DEFAULT_BUDGET_S,
) -> dict[str, Any]:
    """跑一条 issue 的完整分诊，返回可直接展示的报告。"""

    agents = agents or registry.AGENTS
    trace: list[dict] = []
    results: dict[str, dict] = {}

    routing = _call("a1_router", req, agents, trace, budget_s)
    if routing.error or routing.verdict == "unknown":
        return _report(req, trace, requires_human=True, reason="路由环节无结论，兜底转人工")

    issue_type = str(routing.data.get("issue_type") or routing.verdict)
    if issue_type not in ROUTE_TABLE:
        return _report(req, trace, requires_human=True, reason=f"类型 {issue_type} 不在路由表内，兜底转人工")
    if routing.confidence < CONFIDENCE_FLOOR:
        return _report(
            req,
            trace,
            requires_human=True,
            reason=f"类型置信度 {routing.confidence:.2f} 低于阈值 {CONFIDENCE_FLOOR}，兜底转人工",
        )

    results["a1_router"] = routing.to_dict()
    queue = list(ROUTE_TABLE[issue_type])
    requires_human = bool(routing.requires_human)
    reason = ""

    while queue:
        name = queue.pop(0)
        result = _call(name, req.with_upstream(results), agents, trace, budget_s)
        results[name] = result.to_dict()

        if result.verdict == "error":
            requires_human = True
            reason = reason or f"{name} 失败（{result.error}），停止后续环节"
            break
        if result.requires_human:
            requires_human = True
        if result.verdict == "escalate":
            requires_human = True

        queue = _apply_conditional(name, result, queue)

    return _report(req, trace, requires_human=requires_human, reason=reason, results=results)


def _report(
    req: TriageRequest,
    trace: list[dict],
    *,
    requires_human: bool,
    reason: str = "",
    results: dict[str, dict] | None = None,
) -> dict[str, Any]:
    """把各环节结论拼成一张报告。字段名固定，前端和文档都按这个来。"""

    results = results or {}
    router = results.get("a1_router", {})
    labels = results.get("a5_label_owner", {}).get("data", {})
    draft = results.get("a6_reply", {}).get("data", {})
    evidence = results.get("a2_evidence", {}).get("data", {})
    security = results.get("a4_security", {}).get("data", {})

    return {
        "issue_id": req.issue_id,
        "title": req.title,
        "decision": "human" if requires_human else "auto",
        "reason": reason,
        "type": router.get("data", {}).get("issue_type"),
        "priority": labels.get("priority") or security.get("severity"),
        "labels": labels.get("labels", []),
        "owners": labels.get("owners", []),
        "duplicate_of": results.get("a3_duplicate", {}).get("data", {}).get("duplicate_of"),
        "missing_info": evidence.get("missing_info", []),
        "reply_draft": draft.get("body"),
        # 对外回复永不自动发布，草稿一律等人点头
        "reply_gate": "human",
        "requires_human": requires_human,
        "trace": trace,
    }
