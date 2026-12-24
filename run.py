#!/usr/bin/env python3
"""离线演示入口：跑一个告警批次的完整处置链，或跑评测检查。

只用标准库，不联网、不调模型。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.contracts import parse_batch  # noqa: E402
from src.orchestration.hierarchical_flow import run_batch  # noqa: E402

DEFAULT_BATCH = ROOT / "data" / "alerts" / "batch-001.json"


def load_batch(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def print_report(report: dict) -> None:
    print(f"\n=== {report['batch_id']}  {report['window']['start']} ~ {report['window']['end']}")
    print(
        f"    原始 {report['raw_alerts']} 条 → 事件卡 {report['event_count']} 张"
        f"（抑制 {report['suppressed']}，未命中保留 {report['unmatched_kept']}，风暴 {report['storm_events']}）"
    )
    print(f"    决策：{report['decision']}  最高严重度：{report['top_severity']}")
    if report["reasons"]:
        for reason in report["reasons"]:
            print(f"    原因：{reason}")

    print("    事件卡：")
    for event in report["events"]:
        storm = " ⛈风暴" if event["storm"] else ""
        print(
            f"      {event['event_id']}  {event['ne']:<14} {event['domain']:<10} "
            f"{event['severity']:<8} {event['alert_count']}条 {','.join(event['rules'])}{storm}"
        )
        for judgement in event["judgements"]:
            agent = judgement["agent"] or "（无专业域）"
            print(f"          └ {agent:<14} {judgement['verdict']:<10} {judgement['conclusion'] or '—'}")

    if report["root_causes"]:
        print("    根因关联：")
        for group in report["root_causes"]:
            print(f"      {group}")
    if report["conflicts"]:
        print(f"    待会诊冲突：{report['conflicts']}")

    escalation = report["escalation"]
    print(f"    升级等级：{escalation['level']}  路径：{' → '.join(escalation['path']) or '—'}")
    if report["notice_draft"]:
        print(f"    通告草稿：{report['notice_draft']}")

    review = report["review"] or {}
    if review:
        print(f"    复盘：压缩率 {review.get('compression_ratio')}  缺口 {review.get('gaps')}")

    print("    执行轨迹：")
    for row in report["trace"]:
        flag = " ⚠人" if row["requires_human"] else ""
        print(
            f"      {row['step']:>2}. [{row['layer']}] {row['agent']:<14} {row['scope']:<12} "
            f"{row['verdict']:<10} conf={row['confidence']:<5} {row['latency_ms']}ms{flag}"
        )


def run_eval(batch_path: Path) -> int:
    expect = json.loads((ROOT / "data" / "eval" / "cases.json").read_text(encoding="utf-8"))["expect"]
    raw = load_batch(batch_path)
    report = run_batch(parse_batch(raw))

    checks: list[tuple[str, bool, str]] = []
    rules = {rule for event in report["events"] for rule in event["rules"]}
    lost = report["raw_alerts"] - sum(event["alert_count"] for event in report["events"])

    checks.append(("原始告警数 = 40", report["raw_alerts"] == expect["raw_alerts"], str(report["raw_alerts"])))
    checks.append(
        ("事件卡数在 5~30 之间",
         expect["event_count_min"] <= report["event_count"] <= expect["event_count_max"],
         str(report["event_count"])),
    )
    checks.append(("不丢告警", lost == 0, f"差 {lost} 条"))
    missing_rules = [rule for rule in expect["rules_hit"] if rule not in rules]
    checks.append(("6 条规则全部命中", not missing_rules, f"缺 {missing_rules}"))
    checks.append(("风暴事件 ≥1", report["storm_events"] >= expect["storm_events_min"], str(report["storm_events"])))
    mixed = sum(1 for event in report["events"] if event["domain"] == "mixed")
    checks.append(("跨域事件 ≥1", mixed >= expect["mixed_events_min"], str(mixed)))
    checks.append(
        ("未命中告警被保留 ≥1", report["unmatched_kept"] >= expect["unmatched_kept_min"], str(report["unmatched_kept"]))
    )
    checks.append(("决策转人工", (report["decision"] == "human") == expect["requires_human"], report["decision"]))
    checks.append(("处置门槛恒为人", report["action_gate"] == expect["action_gate"], report["action_gate"]))

    passed = 0
    for name, ok, detail in checks:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}（{detail}）")
        passed += 1 if ok else 0
    print(f"\n评测结果：{passed}/{len(checks)} 通过（{passed / len(checks):.0%}）")
    return 0 if passed == len(checks) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="网络告警与故障处置 · 离线演示")
    parser.add_argument("--batch", default=str(DEFAULT_BATCH), help="告警批次 JSON 路径")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--eval", action="store_true", help="跑评测检查")
    args = parser.parse_args()

    batch_path = Path(args.batch)
    if args.eval:
        return run_eval(batch_path)

    report = run_batch(parse_batch(load_batch(batch_path)))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
