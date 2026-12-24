# 任务书 00 · 告警压缩 Agent（A1）+ 层级编排底座

| 项 | 内容 |
| --- | --- |
| 学号 | F25015437 |
| 姓名 | 宋佳威（组长） |
| 平台账号 | Lanren749 |
| 负责的 sub-agent | `a1_compress` 告警压缩 Agent |
| skill 名称 | `alarm-compress` |
| 分支 | `feat/a1-alarm-compress` |
| 评审人 | 全员轮值，方帝斯复核链路/主备规则 |
| 截止 | 骨架 12-24 已完成；A1 v1 12-28；联调 12-30 |

## 一、职责

1. **A1 本体**：把一批原始告警按 6 条主力规则压成事件卡，做风暴抑制，未命中规则的告警单独成卡保留。
2. **层级编排底座**（别人不碰）：L1 压缩 → L2 分域 → L3 关联 → L4 通告 → L5 复盘的分层调度、单 agent 超时降级、执行图留痕。
3. **契约维护**：`src/contracts.py`、`docs/contracts/*.schema.json`。
4. **评测与合并**：维护 `data/eval/cases.json` 与 40 条告警素材，审每个 PR、合成最终仓库、负责答辩。

## 二、为什么 A1 要单独拆

- **失败方式不同**：它错是“把两条不同根因的告警压到一起”，或“把真告警压没了”，比域研判判错更严重，且不可逆。
- **权限不同**：它是唯一能改变告警条数与编号归属的 agent，其他 agent 只能读事件卡。
- **验收标准不同**：别人看结论对不对，它看“不丢告警 + 规则可解释 + 未命中必须保留”。

## 三、skill 规格：`alarm-compress`

| 规则 | 名称 | 判定 | 窗口 |
| --- | --- | --- | --- |
| R1 | 重复上报合并 | 同网元 + 同告警码 | 600s |
| R2 | 同网元邻近合并 | 同网元 + 不同告警码 | 300s |
| R3 | 链路两端合并 | 同 `link_id` | 不限 |
| R4 | 主备伴生合并 | 同卡内 primary 与 backup 并存，保留主用 | 不限 |
| R5 | 风暴抑制 | 卡内任意 60s 窗口 ≥5 条 | 60s |
| R6 | 拓扑同根因合并 | 父子网元（`parent_ne`）且时间接近，可跨域 | 600s |
| R0 | 未命中 | 以上都不命中 → 单独成卡 | — |

输出：`data.events[]`（事件卡）+ `data.stats`（raw / events / suppressed / unmatched_kept / storm_events / rule_hits）。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a1_compress/agent.py` | Python | 已给 v0 全实现，v1 补：规则可配置化、`kpi` 门限参与 R6 |
| `src/agents/a1_compress/SKILL.md` | Markdown | 已给初稿，补规则标定过程 |
| `src/orchestration/hierarchical_flow.py` | Python | 层级编排，组长独占维护 |
| `src/orchestration/registry.py` | Python | agent 注册与负责人登记 |
| `docs/contracts/*.schema.json` | JSON Schema | 字段变更必须同步文档并通知全员 |
| `data/alerts/batch-001.json` | JSON | 40 条告警、3 处真故障、噪声率约 70%，缺一条都不行 |
| `data/eval/cases.json` | JSON | 9 项评测期望，随规则变化同步 |
| `tests/test_a1_compress.py` | unittest | ≥10 用例：R1~R6 各至少 1 条 + R0 保留 + 空批次 |
| `docs/cases/00-压缩误并复盘.md` | Markdown | ≥3 条真实误并案例：错在哪、改了哪条规则 |

## 五、接口约定

- 事件卡字段固定：`event_id / ne / domain / severity / raised_at / primary_alert_id / alert_ids / rules / storm / duplicate_count / unmatched`。
- `alert_ids` 必须覆盖批次里的每一条告警，总和等于 `raw`，这是硬约束。
- `domain` 只允许 `wireless / transport / mixed`；`mixed` 由编排层分派给两个域。
- 编排层字段名不改；成员如确需新增，先提 issue 由组长统一改。

## 六、验收标准

- [ ] `python3 run.py` 打印 40 条 → 22 张事件卡，抑制 18 条，未命中保留 14 条，风暴 1 个。
- [ ] `python3 run.py --eval` 9 项全过。
- [ ] `python3 -m unittest discover -s tests` 全绿。
- [ ] 不丢告警：`sum(len(event.alert_ids)) == 40`。
- [ ] R1~R6 各有命中，且 `data/compression_rules.json` 与代码阈值一致。
- [ ] 任一 agent 抛异常时报告仍产出且 `decision=human`（已覆盖）。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-24（D0） | 选题、仓库、契约 v1、六份任务书 |
| 12-26 | 收齐 5 份 agent v0.1，确认字段对齐 |
| 12-28 | A1 v1 + 全员 PR 评审 |
| 12-30 | 联调、跑评测、修缺陷、合成完整项目 |
| 01-02 | 文档、演示、代码冻结 |

## 八、提交方式

推到 `feat/a1-alarm-compress`，PR 标题 `a1: 压缩规则 v1 + 层级编排联调`，描述里贴 `run.py --eval` 输出。
