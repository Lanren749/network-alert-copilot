"""agent 注册表：编排层只在这里找 agent。"""

from __future__ import annotations

from src.agents.a1_compress import agent as a1_compress
from src.agents.a2_wireless import agent as a2_wireless
from src.agents.a3_transport import agent as a3_transport
from src.agents.a4_rootcause import agent as a4_rootcause
from src.agents.a5_notice import agent as a5_notice
from src.agents.a6_review import agent as a6_review
from src.contracts import AgentResult, AlertBatch

AGENTS = {
    "a1_compress": a1_compress.run,
    "a2_wireless": a2_wireless.run,
    "a3_transport": a3_transport.run,
    "a4_rootcause": a4_rootcause.run,
    "a5_notice": a5_notice.run,
    "a6_review": a6_review.run,
}

AGENT_OWNERS = {
    "a1_compress": "宋佳威（F25015437 / Lanren749）",
    "a2_wireless": "刘俊良（F25011528 / liulian1666）",
    "a3_transport": "方帝斯（F25011202 / fangdisi070903-boop）",
    "a4_rootcause": "韩迪升（F25011522 / SCP-10101）",
    "a5_notice": "陈彦喆（F25015421 / felix1919810）",
    "a6_review": "雷子恒（F25016326 / 17386007248-lang）",
}


def get(name: str):
    fn = AGENTS.get(name)
    if fn is None:
        raise KeyError(f"未注册的 agent：{name}")
    return fn


__all__ = ["AGENTS", "AGENT_OWNERS", "get", "AgentResult", "AlertBatch"]
