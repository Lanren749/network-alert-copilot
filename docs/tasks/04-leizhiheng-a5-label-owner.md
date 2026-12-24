# 任务书 04 · 标签与负责人 Agent（A5）

| 项 | 内容 |
| --- | --- |
| 学号 | F25016326 |
| 姓名 | 雷子恒 |
| 平台账号 | 17386007248-lang |
| 负责的 sub-agent | `a5_label_owner` 标签与负责人 Agent |
| skill 名称 | `label-owner-map` |
| 分支 | `feat/a5-label-owner` |
| 评审人 | 宋佳威（组长） |
| 截止 | v1：12-28 23:59；联调修复：12-30 |

## 一、职责

把上游结论映射成仓库既有标签体系，按模块与 CODEOWNERS 指派负责人，合成优先级。只产出建议，不实际打标签、不 @ 人。

## 二、为什么这个 agent 要单独拆

- **失败方式不同**：它错了会把 issue 指派给错的人，问题在队列里空转几天，比判错类型更隐蔽。
- **权限不同**：它要维护“标签词表 + 负责人映射”这份唯一权威数据，别人只能读。
- **验收标准不同**：别人看结论对不对，它看“标签是否在词表内、负责人是否在职、依据是否可追”。

## 三、skill 规格：`label-owner-map`

| 项 | 内容 |
| --- | --- |
| 描述 | 模块识别 → 标签映射 → 负责人路由 → 优先级合成 |
| 输入 | `TriageRequest.title/body/labels` + `upstream`（A1 类型、A2 缺件、A3 重复、A4 严重度） |
| 输出 | `data = {labels, owners, priority, basis}` |
| 数据源 | `data/labels.json`（词表）、`data/codeowners.json`（模块 → 负责人） |
| 失败模式 | 多模块命中；词表无对应项；CODEOWNERS 指向离队账号；安全单被普通标签覆盖 |

**实现要点**

- 标签只能从词表取；词表里没有的，写进 `basis` 说明“暂无对应标签”，不许自造。
- 多模块命中取最长匹配（`area/api` 优先于 `area`），其余记入 `basis`。
- 安全单强制保留 `security` 标签，优先级取 A4 的严重度映射（critical→P0、high→P0/P1、medium→P1、low→P2）。
- 负责人为空时 `requires_human=true`，不许默认指给组长。
- `basis` 每条都要能指回具体依据：`"A2 判定缺复现步骤 → needs-repro"`。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a5_label_owner/agent.py` | Python | 替换 v0 骨架，实现映射与合成 |
| `src/agents/a5_label_owner/SKILL.md` | Markdown | 已给初稿，补映射表与优先级规则 |
| `data/labels.json` | JSON | 标签词表（已有初稿，你负责定稿并解释每个标签的用途） |
| `data/codeowners.json` | JSON | 模块 → 负责人（教学示意；注明正式仓库应改为解析 CODEOWNERS） |
| `docs/标签规范.md` | Markdown | 标签命名规则、组合规则、优先级映射表 |
| `tests/test_a5_label_owner.py` | unittest | ≥10 用例，覆盖 4 条失败模式 + 安全单优先级 |
| `docs/cases/04-指派误判复盘.md` | Markdown | ≥3 条：错指/漏指的原因与修法 |

## 五、接口约定

- 输出字段固定：`labels`（list[str]）、`owners`（list[str]，形如 `@username`）、`priority`（P0~P3）、`basis`（list[str]）。
- 读取上游时只用 `upstream["a2_evidence"].data.missing_info`、`upstream["a3_duplicate"].data.duplicate_of`、`upstream["a4_security"].data.severity`，字段名不要猜。
- 不写仓库状态（不打标签、不 assign），只返回建议。
- 标签词表的增删要写进 `docs/标签规范.md` 并在 PR 里说明，因为 A6 的模板也依赖标签。

## 六、验收标准

- [ ] `python3 run.py --only doc-001` 输出含 `type/docs` 与对应负责人，`priority=P3`。
- [ ] `python3 run.py --only sec-001` 输出含 `security` 标签且 `priority` 为 P0。
- [ ] 词表外场景不产生自造标签，`basis` 有说明。
- [ ] 离队账号场景 `owners` 回落到模块 owner，并在 `basis` 标记待更新。
- [ ] `python3 -m unittest tests.test_a5_label_owner -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/labels.json`、`data/codeowners.json`、`docs/标签规范.md`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：词表定稿 + 基础映射，先提 PR 对结构 |
| 12-28 | v1：优先级合成 + 10 条单测 + 标签规范文档 |
| 12-30 | 联调：与 A1 类型、A4 严重度对齐，修指派误判 |

## 八、提交方式

分支 `feat/a5-label-owner`，提交前缀 `a5:`，PR 里贴 3 条样本的 `labels/owners/priority/basis` 与单测输出。
