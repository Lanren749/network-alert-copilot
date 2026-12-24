#!/usr/bin/env python3
"""离线演示入口：跑 fixture、跑单条、跑评测集。

只用标准库，不联网、不调模型。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.contracts import TriageRequest  # noqa: E402
from src.orchestration.router_flow import run_triage  # noqa: E402


def load_issues() -> list[dict]:
    with open(ROOT / "data" / "fixtures" / "issues.json", encoding="utf-8") as fh:
        return json.load(fh)["issues"]


def to_request(raw: dict) -> TriageRequest:
    return TriageRequest(
        issue_id=raw["issue_id"],
        repo=raw.get("repo", ""),
        title=raw.get("title", ""),
        body=raw.get("body", ""),
        author=raw.get("author", ""),
        labels=list(raw.get("labels", [])),
        created_at=raw.get("created_at", ""),
    )


def print_report(report: dict) -> None:
    print(f"\n=== {report['issue_id']} · {report['title']}")
    print(f"    类型：{report['type']}  优先级：{report['priority']}  决策：{report['decision']}")
    if report["reason"]:
        print(f"    原因：{report['reason']}")
    if report["labels"]:
        print(f"    标签：{', '.join(report['labels'])}")
    if report["owners"]:
        print(f"    负责人：{', '.join(report['owners'])}")
    if report["duplicate_of"]:
        print(f"    重复于：{report['duplicate_of']}")
    if report["missing_info"]:
        print(f"    缺件：{', '.join(report['missing_info'])}")
    print("    执行轨迹：")
    for row in report["trace"]:
        flag = " ⚠人" if row["requires_human"] else ""
        print(
            f"      {row['step']}. {row['agent']:<16} {row['verdict']:<16} "
            f"conf={row['confidence']:<5} {row['latency_ms']}ms{flag}"
        )
    if report["reply_draft"]:
        print(f"    回复草稿：{report['reply_draft']}")


def run_eval() -> int:
    with open(ROOT / "data" / "eval" / "cases.json", encoding="utf-8") as fh:
        cases = json.load(fh)["cases"]
    issues = {item["issue_id"]: item for item in load_issues()}

    passed = 0
    for case in cases:
        raw = issues.get(case["issue_id"])
        if raw is None:
            print(f"[MISS] {case['issue_id']} 在 fixtures 里找不到")
            continue
        report = run_triage(to_request(raw))
        trace_agents = [row["agent"] for row in report["trace"]]

        problems: list[str] = []
        if report["type"] != case["expect_type"]:
            problems.append(f"type 期望 {case['expect_type']} 实际 {report['type']}")
        if report["requires_human"] != case["expect_requires_human"]:
            problems.append(
                f"requires_human 期望 {case['expect_requires_human']} 实际 {report['requires_human']}"
            )
        missing = [agent for agent in case["expect_trace_agents"] if agent not in trace_agents]
        if missing:
            problems.append(f"轨迹缺少 {missing}")

        if problems:
            print(f"[FAIL] {case['issue_id']}: " + "；".join(problems))
        else:
            passed += 1
            print(f"[PASS] {case['issue_id']}")

    total = len(cases)
    rate = passed / total if total else 0.0
    print(f"\n评测结果：{passed}/{total} 通过（{rate:.0%}）")
    return 0 if passed == total else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Issue 智能分诊离线演示")
    parser.add_argument("--only", help="只跑指定 issue_id")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    parser.add_argument("--eval", action="store_true", help="跑评测集")
    args = parser.parse_args()

    if args.eval:
        return run_eval()

    issues = load_issues()
    if args.only:
        issues = [item for item in issues if item["issue_id"] == args.only]
        if not issues:
            print(f"没有找到 {args.only}", file=sys.stderr)
            return 2

    reports = [run_triage(to_request(raw)) for raw in issues]

    if args.json:
        print(json.dumps(reports, ensure_ascii=False, indent=2))
        return 0

    for report in reports:
        print_report(report)
    auto = sum(1 for item in reports if item["decision"] == "auto")
    print(f"\n共 {len(reports)} 条：自动分诊 {auto} 条，转人工 {len(reports) - auto} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
