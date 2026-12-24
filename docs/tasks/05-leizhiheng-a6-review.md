# 任务书 05 · 复盘与留痕 Agent（A6）

| 项 | 内容 |
| --- | --- |
| 学号 | F25016326 |
| 姓名 | 雷子恒 |
| 平台账号 | 17386007248-lang |
| 负责的 sub-agent | `a6_review` 复盘与留痕 Agent |
| skill 名称 | `incident-review` |
| 分支 | `feat/a6-incident-review` |
| 评审人 | 宋佳威（组长） |
| 截止 | v0.1：12-26；v1：12-28 23:59；联调修复：12-30 |

## 一、你负责什么

根据压缩统计、事件卡、域结论、升级结论和执行轨迹，生成复盘稿：时间线、压缩率、SLA 是否达标、留痕缺口。数据不全时标“数据不全”，**不编数字**。

## 二、为什么这个 agent 单独拆

- **失败方式不同**：它错是“复盘数字编错了”，直接导致事故定责失真，且事后无法纠正。
- **权限不同**：它读全链路轨迹（含每个 agent 的耗时与判定），但只读不改，不重算别人的结论。
- **验收标准不同**：别人看结论，它看“每个数字能不能在 trace 里找到出处”。

## 三、skill 规格：`incident-review`

| 项 | 内容 |
| --- | --- |
| 输入 | `upstream["a1_compress"].stats`、`upstream["events"]`、`upstream["a4_rootcause"]`、`upstream["a5_notice"]`、`upstream["trace"]` |
| 输出 | `data = {compression_ratio, timeline, sla_breaches, gaps, verdict_note}` |
| 计算 | `compression_ratio = 事件卡数 / 原始告警数`（两位小数）；SLA 按 `data/escalation.json` 的 `sla_minutes` |
| 失败模式 | 缺 trace；事件无结论；空批次算成 0 或 1；只报喜不报缺口 |

**实现要点**

- `timeline` 每行 `{at, what, by}`，`by` 用 agent id，别写人名。
- `gaps` 必须覆盖：没有域结论的事件、`error` 环节、`degraded` 结论、缺拓扑的网元。
- 压缩率分母为 0 时返回 `None` 并写“数据不全”，不要给 0。
- 复盘只陈述事实，不做归责（不写“某某操作失误”）。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a6_review/agent.py` | Python | 替换 v0 骨架，实现统计与时间线 |
| `src/agents/a6_review/SKILL.md` | Markdown | 补指标口径与留痕字段清单 |
| `docs/留痕字段规范.md` | Markdown | 每步该记哪些字段、谁负责记 |
| `tests/test_a6_review.py` | unittest | ≥10 用例：4 条失败模式 + 空批次 + SLA 判定 |
| `docs/cases/05-复盘失真复盘.md` | Markdown | ≥3 条：数字算错、缺口漏记、归责越界各至少 1 条 |

## 五、接口约定

- 输出字段名固定：`compression_ratio`（float|null）、`timeline`（list）、`sla_breaches`（list）、`gaps`（list[str]）、`verdict_note`（str）。
- 只读，不重算压缩规则、不改域结论、不修改 trace。
- 不把网元名、工单号写进复盘样例（演示数据都是造数据，但规范要写清）。

## 六、验收标准

- [ ] `python3 run.py --json` 中 `compression_ratio` 约 0.55（22/40），与报告 `event_count` 一致。
- [ ] `timeline` 至少包含首条告警、跨域并组、定级三个节点，每行有 `by`。
- [ ] 存在 `degraded`/无结论事件时 `gaps` 非空。
- [ ] 空批次返回 `compression_ratio=null` 且 `gaps` 含“数据不全”，不抛异常。
- [ ] `python3 -m unittest tests.test_a6_review -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`docs/留痕字段规范.md`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：压缩率 + 基础时间线，先提 PR 对齐字段 |
| 12-28 | v1：SLA 判定 + 缺口清单 + 10 条单测 |
| 12-30 | 联调：与 A5 对齐时间线与定级节点，出最终复盘样例 |

## 八、提交方式

分支 `feat/a6-incident-review`，提交前缀 `a6:`，PR 里贴完整复盘 JSON 与单测输出。

## 九、卡住了找谁

- 契约/字段 → 宋佳威；压缩统计口径 → 宋佳威（A1）；定级与 SLA → 陈彦喆（A5）
