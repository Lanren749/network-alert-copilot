"""A1 路由分诊 Agent —— 负责人：宋佳威（F25015437 / Lanren749）

任务书：docs/tasks/00-songjiawei-a1-router.md
skill：triage-router（规则通道 + 关键词权重的双通道分类器）

职责：只判类型、优先级和置信度，不做任何指派，也不猜测维护者意图。
"""

from __future__ import annotations

from src.contracts import AgentResult, TriageRequest

AGENT_ID = "a1_router"

# 标题命中权重高于正文，避免正文里的一句“顺便问一下”把类型带偏
TITLE_WEIGHT = 2
BODY_WEIGHT = 1

SIGNALS: dict[str, tuple[str, ...]] = {
    "security": (
        "漏洞", "安全", "cve-", "xss", "csrf", "sql注入", "rce", "越权", "提权",
        "泄露", "注入", "拒绝服务", "vulnerability", "security", "exploit",
    ),
    "bug": (
        "崩溃", "报错", "异常", "失败", "无法", "不能", "闪退", "卡死", "白屏",
        "crash", "error", "traceback", "exception", "bug", "不生效", "复现",
    ),
    "feature": (
        "建议", "希望支持", "能否增加", "新增", "功能请求", "增强", "支持一下",
        "feature", "enhancement", "request", "proposal",
    ),
    "question": (
        "怎么", "如何", "请问", "为什么", "是否支持", "求助", "问一下",
        "how to", "how do", "question", "help",
    ),
    "docs": (
        "文档", "说明", "翻译", "错别字", "typo", "readme", "注释缺失", "示例错误",
        "docs", "documentation",
    ),
}


def _score(text: str, weight: int, words: tuple[str, ...]) -> int:
    lowered = text.lower()
    return weight * sum(1 for word in words if word in lowered)


def run(req: TriageRequest) -> AgentResult:
    title = req.title or ""
    body = req.body or ""

    scores = {
        issue_type: _score(title, TITLE_WEIGHT, words) + _score(body, BODY_WEIGHT, words)
        for issue_type, words in SIGNALS.items()
    }
    ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    top_type, top_score = ranked[0]
    total = sum(scores.values())

    if top_score == 0:
        return AgentResult(
            agent=AGENT_ID,
            verdict="unknown",
            confidence=0.0,
            evidence=["标题与正文未命中任何类型信号"],
            data={"issue_type": None, "candidates": [], "fallback_reason": "无信号命中"},
            requires_human=True,
        )

    confidence = round(top_score / total, 2) if total else 0.0
    second_type, second_score = ranked[1] if len(ranked) > 1 else (None, 0)
    candidates = [name for name, score in ranked if score > 0]

    # 两类得分打平：类型冲突，交给兜底，不硬选
    if second_type is not None and second_score == top_score:
        return AgentResult(
            agent=AGENT_ID,
            verdict="unknown",
            confidence=0.0,
            evidence=[f"{top_type} 与 {second_type} 得分相同（{top_score}），类型冲突"],
            data={"issue_type": None, "candidates": candidates, "fallback_reason": "类型冲突"},
            requires_human=True,
        )

    priority = "P0" if top_type == "security" else ("P2" if top_type == "docs" else "P1")

    return AgentResult(
        agent=AGENT_ID,
        verdict="ok",
        confidence=confidence,
        evidence=[f"{name} 命中 {score} 分" for name, score in ranked if score > 0],
        data={
            "issue_type": top_type,
            "priority": priority,
            "candidates": candidates,
            "scores": {name: score for name, score in ranked if score > 0},
        },
    )
