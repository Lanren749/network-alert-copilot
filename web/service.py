"""Web 层的薄封装：只做入参校验与调用，判定逻辑全部沿用编排层与 agent。

护栏（与命令行完全一致，界面无法绕开）：
1. 处置链只有 run_batch 一个入口，报告里的 action_gate 恒为 human；
2. 本模块不提供确认告警、断网、重启、割接、发送通告的入口；
3. 入参不合格在边界就拒掉，不让脏数据进链路冒充正常结论。
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.contracts import AlertBatch, parse_batch
from src.orchestration import registry
from src.orchestration.hierarchical_flow import run_batch

ROOT = Path(__file__).resolve().parents[1]
BATCH_DIR = ROOT / "data" / "alerts"

# 演示用体量足够，留足余量同时防止一次传几十万条把 4C4G 打满
MAX_ALERTS = 2000

REQUIRED_ALERT_FIELDS = ("alert_id", "ne", "alarm_code", "raised_at")


class InputError(ValueError):
    """入参不合法：直接回 400，不进链路、不产生假结论。"""


def list_batches() -> list[dict[str, Any]]:
    """列出仓库里可选的告警批次（批量取批次头信息，坏文件跳过并标注）。"""

    rows: list[dict[str, Any]] = []
    for path in sorted(BATCH_DIR.rglob("*.json")):
        rel = path.relative_to(BATCH_DIR).as_posix()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            alerts = raw.get("alerts") or []
            rows.append(
                {
                    "name": rel,
                    "batch_id": raw.get("batch_id"),
                    "raw_alerts": len(alerts) if isinstance(alerts, list) else 0,
                    "window": {"start": raw.get("window_start"), "end": raw.get("window_end")},
                    "note": raw.get("note", ""),
                    "readable": True,
                }
            )
        except (OSError, ValueError, UnicodeError) as exc:
            rows.append(
                {
                    "name": rel,
                    "batch_id": None,
                    "raw_alerts": 0,
                    "window": {"start": None, "end": None},
                    "note": f"无法读取：{type(exc).__name__}",
                    "readable": False,
                }
            )
    return rows


def load_named_batch(name: str) -> dict[str, Any]:
    """按相对路径读服务器上的批次；只允许 data/alerts 下的 .json，挡掉路径穿越。"""

    if not isinstance(name, str) or not name.strip():
        raise InputError("批次名不能为空")

    candidate = (BATCH_DIR / name).resolve()
    try:
        candidate.relative_to(BATCH_DIR.resolve())
    except ValueError:
        raise InputError(f"批次名越界：{name}") from None
    if candidate.suffix != ".json" or not candidate.is_file():
        raise InputError(f"批次不存在：{name}")

    try:
        raw = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeError) as exc:
        raise InputError(f"批次读取失败：{type(exc).__name__}") from exc
    return raw


def _check_alert(item: Any, index: int) -> None:
    if not isinstance(item, dict):
        raise InputError(f"第 {index} 条告警不是 JSON 对象")
    missing = [key for key in REQUIRED_ALERT_FIELDS if not item.get(key)]
    if missing:
        raise InputError(f"第 {index} 条告警缺字段：{'、'.join(missing)}")
    try:
        datetime.fromisoformat(str(item["raised_at"]))
    except ValueError:
        raise InputError(f"第 {index} 条告警 raised_at 不是 ISO 8601 时间：{item['raised_at']}") from None


def _normalise_time(item: dict[str, Any], key: str) -> None:
    """把 `...Z` 归一成 `+00:00`：Python 3.10 的 fromisoformat 不认 Z 后缀。"""

    value = item.get(key)
    if isinstance(value, str) and value.endswith("Z"):
        item[key] = value[:-1] + "+00:00"


def to_batch(raw: Any) -> AlertBatch:
    """校验上传/选中的批次是否符合契约，再交给编排层。"""

    if not isinstance(raw, dict):
        raise InputError("批次必须是 JSON 对象")
    if not raw.get("batch_id"):
        raise InputError("批次缺 batch_id")
    alerts = raw.get("alerts")
    if not isinstance(alerts, list):
        raise InputError("批次缺 alerts 数组")
    if len(alerts) > MAX_ALERTS:
        raise InputError(f"单批告警上限 {MAX_ALERTS} 条，本次 {len(alerts)} 条")

    for index, item in enumerate(alerts, 1):
        if isinstance(item, dict):
            _normalise_time(item, "raised_at")
            _normalise_time(item, "cleared_at")
        _check_alert(item, index)

    try:
        return parse_batch(raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise InputError(f"批次结构不符合契约：{exc}") from exc


def analyze(*, batch_name: str | None = None, document: Any | None = None) -> dict[str, Any]:
    """跑一次完整处置链，返回报告与本次运行元信息。"""

    if bool(batch_name) == bool(document is not None):
        raise InputError("batch 与 document 必须二选一")

    if batch_name:
        raw = load_named_batch(batch_name)
        source = {"type": "server_batch", "name": batch_name}
    else:
        raw = document
        source = {"type": "upload", "name": "上传批次"}

    batch = to_batch(raw)
    started = time.perf_counter()
    report = run_batch(batch)
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    return {
        "source": source,
        "elapsed_ms": elapsed_ms,
        "finished_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "report": report,
    }


def policy() -> dict[str, Any]:
    """治理规则：页面与接口都按这里展示，避免界面自己另说一套。"""

    return {
        "action_gate": "human",
        "rules": [
            "处置动作（确认告警、断网、重启、割接）与对外通告必须人工执行",
            "通告只出草稿，系统不提供发送入口",
            "数据缺失判 degraded、域间冲突判 conflict，都转人工，不自动抹平",
            "agent 崩溃或契约违规按 error 处理，整单转人工",
        ],
        "domains": ["wireless", "transport"],
        "agents": [
            {"id": name, "owner": registry.AGENT_OWNERS.get(name, "未登记")}
            for name in registry.AGENTS
        ],
    }
