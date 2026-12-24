# 任务书 03 · 安全分诊 Agent（A4）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011522 |
| 姓名 | 韩迪升 |
| 平台账号 | SCP-10101 |
| 负责的 sub-agent | `a4_security` 安全分诊 Agent |
| skill 名称 | `security-triage` |
| 分支 | `feat/a4-security-triage` |
| 评审人 | 宋佳威（组长） |
| 截止 | v1：12-28 23:59；联调修复：12-30 |

## 一、职责

识别安全类 issue，判严重度，转私密通道，定 SLA 与升级路径，并守“可公开字段白名单”——任何会公开漏洞细节的输出都由它拦截。

## 二、为什么这个 agent 要单独拆

- **失败方式不同**：它错了不是“分类不准”，而是“漏洞细节被公开”，属于不可回滚的事故。
- **权限不同**：它是链路上唯一能对内容做脱敏、且唯一一律 `escalate` 的 agent；别人能把结论自动闭环，它不能。
- **验收标准不同**：别人看准确率，它看“有没有漏放公开”和“SLA 是否守住”。

## 三、skill 规格：`security-triage`

| 项 | 内容 |
| --- | --- |
| 描述 | 安全信号识别 + 严重度判定 + SLA 计算 + 公开字段白名单 + 脱敏清单 |
| 输入 | `TriageRequest.title/body`，`upstream["a1_router"]` |
| 输出 | `data = {severity, sla_hours, private_channel, public_fields, escalate_to, redactions}` |
| verdict | 一律 `escalate`，`requires_human=true` |
| 严重度 | critical / high / medium / low，对应 SLA 24h / 24h / 72h / 168h |
| 失败模式 | 正文贴了利用代码；安全报告伪装成普通 bug；严重度判低导致超时；无关“安全”字样误升级 |

**实现要点**

- 影响面判定优先于关键词：出现“越权 / 读取他人数据 / 远程执行 / 绕过鉴权”直接 critical 或 high。
- `public_fields` 只允许 `issue_url`、`reporter_handle`、`affected_module`；其余字段必须进 `redactions`。
- 误升级（如“安全检查清单文档”）要能回落：`verdict="ok"` + `handoff` 交回普通链路，并在 `evidence` 写明为什么不升级。
- 复用真实安全披露流程（GitHub Security Advisory 的思路），但演示只输出本地结构化结果，不发任何外部请求。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a4_security/agent.py` | Python | 替换 v0 骨架，实现识别 + 严重度 + 脱敏 |
| `src/agents/a4_security/SKILL.md` | Markdown | 已给初稿，补严重度矩阵与 SLA 表 |
| `tests/test_a4_security.py` | unittest | ≥10 用例，覆盖 4 条失败模式 + 四档严重度 + SLA 断言 |
| `data/security/severity_matrix.md` | Markdown | 严重度判定矩阵（影响面 × 可利用性） |
| `docs/cases/03-安全漏放复盘.md` | Markdown | ≥3 条：漏放/误升级各至少 1 条 |
| `data/fixtures/extra/a4_security.json` | JSON | 4 条自造样本（真漏洞 / 伪装 bug / 误升级 / 空正文） |

## 五、接口约定

- `requires_human` 恒为 `true`；宁可多升级，不可自动闭环。
- `data.severity` 只允许四档字符串；`sla_hours` 必须是整数，且 high/critical ≤24。
- 下游 A6 只能用 `public_fields` 里的字段写草稿；你需要在 `redactions` 里列出被删掉的内容类别，方便 A6 对照。
- 误升级回落时必须给 `handoff="a5_label_owner"`，并保证 `data.severity=null`，不要让 A5 以为这是安全单。
- 不调用网络、不发评论、不创建 advisory；演示数据全部自造脱敏。

## 六、验收标准

- [ ] `python3 run.py --only sec-001` 走 `a4_security`，报告 `decision=human`，`priority` 为 P0/high 一档。
- [ ] 高危样本的 `sla_hours` ≤ 24，单测里有断言。
- [ ] 草稿类输出（若 A6 已实现）不含 `redactions` 里的内容类别对应文本。
- [ ] 误升级样本回落成功，链路继续到 `a5_label_owner`，`decision` 可为 auto。
- [ ] `python3 -m unittest tests.test_a4_security -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/security/`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：信号识别 + 严重度四档，先提 PR 确认 `data` 字段 |
| 12-28 | v1：SLA 表、脱敏清单、10 条单测、严重度矩阵 |
| 12-30 | 联调：与 A6 对齐 `public_fields`，跑通 sec-001 全链路 |

## 八、提交方式

分支 `feat/a4-security-triage`，提交前缀 `a4:`，PR 里贴 sec-001 的完整轨迹与单测输出。
