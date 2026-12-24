# 任务书 03 · 跨域根因关联 Agent（A4）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011522 |
| 姓名 | 韩迪升 |
| 平台账号 | SCP-10101 |
| 负责的 sub-agent | `a4_rootcause` 跨域根因关联 Agent |
| skill 名称 | `cross-domain-rootcause` |
| 分支 | `feat/a4-rootcause` |
| 评审人 | 宋佳威（组长） |
| 截止 | v0.1：12-26；v1：12-28 23:59；联调修复：12-30 |

## 一、你负责什么

把各事件卡的域结论汇总起来，按拓扑父子关系和时间窗判断“这是不是同一个根因”，输出根因分组；两个域结论互相矛盾时，只登记冲突并升级会诊，**绝不自动选一个抹平**。

## 二、为什么这个 agent 单独拆

- **失败方式不同**：它错是把两个无关故障并成一个，导致真正的第二个故障没人处理。
- **权限不同**：它是唯一能读全量事件卡和所有域结论的角色，其余 agent 只读自己那一条。
- **验收标准不同**：别人看单条结论，它看“并组/拆组是否有拓扑与时间依据，冲突是否被保留”。

## 三、skill 规格：`cross-domain-rootcause`

| 项 | 内容 |
| --- | --- |
| 输入 | `upstream["a1_compress"]`（事件卡）、`upstream["events"]`（带 judgements）、`data/topology.json` |
| 输出 | `data = {groups, conflicts, notes}` |
| 并组依据 | 拓扑父子关系成立 + 时间差在窗口内（600s）+ 域结论不互相否定 |
| verdict | `ok` / `conflict`（有未裁定冲突）/ `degraded`（拓扑缺失） |
| 失败模式 | 父子关系成立但时间超窗；两域各认本方根因；拓扑查不到网元；噪声被强行入组 |

**实现要点**

- `groups[].nodes` 列出参与网元，`domain_span` 列出涉及的专业域，跨域组要显式标出。
- 冲突只写 `conflicts`，并在 `notes` 写清“待人工会诊”，不要给建议裁决。
- 噪声事件（`rules=["R0-未命中"]`）不得入组，单测必须覆盖。
- 拓扑查不到 → `degraded` + `notes` 指名哪个网元缺拓扑，不要凭命名猜。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a4_rootcause/agent.py` | Python | 替换 v0 骨架，实现并组与冲突登记 |
| `src/agents/a4_rootcause/SKILL.md` | Markdown | 补并组判定流程与冲突登记规范 |
| `data/topology.json` | JSON | 可补链路与父子关系（改动要在 PR 说明） |
| `tests/test_a4_rootcause.py` | unittest | ≥10 用例：4 条失败模式 + 跨域并组 + 冲突保留 |
| `docs/根因判定说明.md` | Markdown | 并组/拆组的判定表，含 3 个真实例子的推演 |
| `docs/cases/03-根因误并复盘.md` | Markdown | ≥3 条：误并、误拆、冲突被抹平各至少 1 条 |

## 五、接口约定

- 输出字段名固定：`groups`（list）、`conflicts`（list）、`notes`（list[str]）。
- 每个 group 必须有：`group_id / event_ids / nodes / domain_span / conclusion / confidence`。
- 不重新做域研判，不改别人的 `conclusion`；只做“并/拆/登记”。
- 冲突登记后整单会转人工，所以冲突必须是真矛盾（同一事件两域各认本方根因），不是措辞差异。

## 六、验收标准

- [ ] `python3 run.py --json` 中 `EVT-03`（mixed）被并成一个跨域根因组，`domain_span` 同时含 wireless 与 transport。
- [ ] 噪声事件（如 `EVT-06`）不出现在任何 group 里。
- [ ] 构造两域矛盾样本时返回 `verdict="conflict"` 且 `conflicts` 非空、`decision=human`。
- [ ] 拓扑缺失样本返回 `degraded` 且 `notes` 指名网元。
- [ ] `python3 -m unittest tests.test_a4_rootcause -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/topology.json`、自己的说明与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：并组逻辑跑通，先提 PR 对齐字段 |
| 12-28 | v1：冲突登记 + 10 条单测 + 判定说明 |
| 12-30 | 联调：与 A2/A3 对齐“谁引起谁”的表述，按 A5 反馈补结论粒度 |

## 八、提交方式

分支 `feat/a4-rootcause`，提交前缀 `a4:`，PR 里贴跨域组的完整 JSON 与单测输出。

## 九、卡住了找谁

- 契约/字段 → 宋佳威；无线侧依据 → 刘俊良（A2）；传输侧依据 → 方帝斯（A3）
