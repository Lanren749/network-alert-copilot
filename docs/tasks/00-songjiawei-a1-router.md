# 任务书 00 · 路由分诊 Agent（A1）+ 编排底座

| 项 | 内容 |
| --- | --- |
| 学号 | F25015437 |
| 姓名 | 宋佳威（组长） |
| 平台账号 | Lanren749 |
| 负责的 sub-agent | `a1_router` 路由分诊 Agent |
| skill 名称 | `triage-router` |
| 分支 | `feat/a1-triage-router` |
| 评审人 | 全员轮值，方帝斯复核分类口径 |
| 截止 | 骨架 12-24 已完成；A1 v1 12-28；联调 12-30 |

## 一、职责

1. **A1 本体**：读 issue 标题与正文，判定类型（bug / feature / question / docs / security）与优先级，给出置信度和候选类型；置信度低于 0.40 或两类打平时走兜底，禁止猜。
2. **编排底座**（别人不碰的那层）：路由表、条件跳转、单 agent 超时降级、执行轨迹留痕。
3. **契约维护**：`src/contracts.py`、`docs/contracts/*.schema.json`。
4. **评测与合并**：维护 `data/eval/cases.json`，跑 `python3 run.py --eval`，审每个 PR、合成最终仓库、负责答辩。

## 二、为什么 A1 要单独拆出来

- **失败方式不同**：它错不是“判错一条”，而是“把整条链带错方向”，所以它的兜底必须比别的 agent 更保守。
- **权限不同**：它有选路权，也就是能决定别的 agent 会不会被调用，其他 agent 都没有这个权力。
- **验收标准不同**：别人看“单条结论对不对”，它看“兜底是否守住 + 链路是否可解释”。

## 三、skill 规格：`triage-router`

| 项 | 内容 |
| --- | --- |
| 描述 | 规则通道（关键词权重）+ 预留模型通道的分类器，输出类型、置信度、候选类型、兜底原因 |
| 输入 | `TriageRequest.title`（权重 2）、`body`（权重 1） |
| 输出 | `data = {issue_type, priority, candidates, scores, fallback_reason?}` |
| 判定阈值 | 置信度 < 0.40 → 兜底；两类得分相等 → 兜底；零命中 → 兜底 |
| 失败模式 | 安全类被 bug 词淹没；正文粘贴整段日志导致关键词偏移；中英混写；两类打平 |
| 兜底 | `verdict="unknown"` + `requires_human=true`，不进入任何下游 agent |

**v1 必须补的东西**：模型通道接口（`classify_by_model(text)` 占位，返回 `None` 时回落规则通道）、优先级规则细化（安全 P0、bug P1、docs P3）、以及至少 12 条分类回归用例。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a1_router/agent.py` | Python | 已给 v0，需补模型通道与优先级细化 |
| `src/agents/a1_router/SKILL.md` | Markdown | 已给初稿，需补阈值依据与回归结论 |
| `src/orchestration/router_flow.py` | Python | 编排底座，组长独占维护 |
| `src/orchestration/registry.py` | Python | agent 注册与负责人登记表 |
| `docs/contracts/*.schema.json` | JSON Schema | 字段变更必须同步文档并通知全员 |
| `data/eval/cases.json` | JSON | 每条含 `expect_type` / `expect_requires_human` / `expect_trace_agents` |
| `tests/test_a1_router.py` | unittest | ≥12 用例，覆盖第三节 4 条失败模式 |
| `docs/cases/00-路由误判复盘.md` | Markdown | ≥3 条真实误判，写清“错在哪、改了什么规则” |
| `README.md` | Markdown | 团队信息与架构，随进度更新 |

## 五、接口约定

- 输出必须满足 `docs/contracts/agent_result.schema.json`；`verdict` 只允许 `ok` / `unknown`。
- `data.issue_type` 必须在 `src/contracts.py` 的 `ISSUE_TYPES` 内，否则编排层直接兜底。
- 编排层只认 `ROUTE_TABLE` 的 key，新增类型必须同时改路由表并通知全员。
- 全员只能通过 `AgentResult.data` 通信，不允许互相 import。

## 六、验收标准

- [ ] `python3 run.py` 8 条 fixture 全跑通，轨迹步数符合 README 的路由图。
- [ ] `python3 run.py --eval` 在成员实现完成后 8/8 通过。
- [ ] `python3 -m unittest discover -s tests` 全绿。
- [ ] 兜底用例：`unk-001` 只走 1 步且 `decision=human`。
- [ ] 6 个 agent 任一抛异常时，报告仍能产出并标记 `decision=human`（`tests/test_flow.py` 已覆盖）。
- [ ] 契约字段零漂移：`git diff` 里没人私改 `contracts.py` 字段名。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-24（D0） | 选题、仓库、契约 v1、六份任务书、派活 |
| 12-26 | 收齐各 agent v0.1 骨架，确认结构对齐 |
| 12-28 | A1 v1 + 全员 PR 评审 |
| 12-30 | 联调、跑评测、修缺陷、合成完整项目 |
| 01-02 | 文档、演示、代码冻结，提交 |

## 八、提交方式

推到 `feat/a1-triage-router`，PR 标题 `a1: 路由分诊 v1 + 编排底座联调`，PR 描述里贴 `run.py --eval` 输出。
