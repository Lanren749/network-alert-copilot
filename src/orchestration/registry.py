"""agent 注册表：编排层只在这里找 agent，不直接 import 各实现。"""

from __future__ import annotations

from src.agents.a1_router import agent as a1_router
from src.agents.a2_evidence import agent as a2_evidence
from src.agents.a3_duplicate import agent as a3_duplicate
from src.agents.a4_security import agent as a4_security
from src.agents.a5_label_owner import agent as a5_label_owner
from src.agents.a6_reply import agent as a6_reply
from src.contracts import AgentResult, TriageRequest

AGENTS = {
    "a1_router": a1_router.run,
    "a2_evidence": a2_evidence.run,
    "a3_duplicate": a3_duplicate.run,
    "a4_security": a4_security.run,
    "a5_label_owner": a5_label_owner.run,
    "a6_reply": a6_reply.run,
}

AGENT_OWNERS = {
    "a1_router": "宋佳威（F25015437 / Lanren749）",
    "a2_evidence": "刘俊良（F25011528 / liulian1666）",
    "a3_duplicate": "方帝斯（F25011202 / fangdisi070903-boop）",
    "a4_security": "韩迪升（F25011522 / SCP-10101）",
    "a5_label_owner": "雷子恒（F25016326 / 17386007248-lang）",
    "a6_reply": "陈彦喆（F25015421 / felix1919810）",
}


def get(name: str):
    fn = AGENTS.get(name)
    if fn is None:
        raise KeyError(f"未注册的 agent：{name}")
    return fn


__all__ = ["AGENTS", "AGENT_OWNERS", "get", "AgentResult", "TriageRequest"]
