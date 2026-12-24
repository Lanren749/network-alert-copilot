# 任务书 05 · 回复草稿 Agent（A6）

| 项 | 内容 |
| --- | --- |
| 学号 | F25015421 |
| 姓名 | 陈彦喆 |
| 平台账号 | felix1919810 |
| 负责的 sub-agent | `a6_reply` 回复草稿 Agent |
| skill 名称 | `reply-drafter` |
| 分支 | `feat/a6-reply-drafter` |
| 评审人 | 宋佳威（组长） |
| 截止 | v1：12-28 23:59；联调修复：12-30 |

## 一、职责

按类型与上游结论生成对外回复草稿，逐句给出依据引用，做语气与合规自检。草稿一律不自动发布。

## 二、为什么这个 agent 要单独拆

- **失败方式不同**：它错了是把承诺、指责或漏洞细节写到公众面前，属于“对外发言”风险，和其他环节的内部错误不是一个等级。
- **权限不同**：它是链路唯一“对外出口”，必须受 `reply_gate="human"` 约束，任何情况下不能自动发布。
- **验收标准不同**：别人看字段对不对，它看“每句话有没有依据、有没有过度承诺”。

## 三、skill 规格：`reply-drafter`

| 项 | 内容 |
| --- | --- |
| 描述 | 六类模板（bug 追问 / bug 已确认 / 需求受理 / 提问答复 / 文档修正 / 安全专用）+ 依据引用 + 合规自检 |
| 输入 | `TriageRequest` + `upstream`（A2 `missing_info`/`ask_list`、A3 `duplicate_of`、A4 `public_fields`/`redactions`、A5 `labels`/`owners`） |
| 输出 | `data = {body, citations, pending_confirmation}` |
| verdict | 恒为 `ok`；agent 自身不设 `requires_human`，发布门槛由报告 `reply_gate="human"` 表达 |
| 失败模式 | 追问写成指责；承诺修复时间；引用不存在的依据；安全单草稿泄露复现脚本 |

**实现要点**

- 模板选择顺序：安全 > 重复 > 缺证据追问 > 需求受理 > 提问答复 > 文档修正。
- `citations` 每条必须是 `{"sentence": ..., "source": "a2_evidence.missing_info[0]"}`，`source` 必须能指回真实字段。
- 合规自检清单（写在代码里逐条检查）：不含时间承诺、不含内部链接、不含未授权 @、不含 `redactions` 内容。
- 安全单草稿直接判空并 `pending_confirmation` 写明“安全单不生成公开草稿，走私密通道”，比硬写更安全。
- 草稿长度控制在 120~200 字，中文标点，不用感叹号。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a6_reply/agent.py` | Python | 替换 v0 骨架，实现模板 + 引用 + 自检 |
| `src/agents/a6_reply/SKILL.md` | Markdown | 已给初稿，补模板清单与合规检查表 |
| `data/reply_templates.md` | Markdown | 六类模板原文（可直接用于评审） |
| `tests/test_a6_reply.py` | unittest | ≥10 用例，覆盖 4 条失败模式 + 六类模板各一条 |
| `docs/cases/05-回复事故复盘.md` | Markdown | ≥3 条：过度承诺 / 语气 / 泄露各至少 1 条 |
| `data/fixtures/extra/a6_reply.json` | JSON | 3 条造样本，验证模板选择顺序 |

## 五、接口约定

- 只读上游 `data` 字段，不重新判类型、不重新算标签。
- `citations` 与 `body` 必须一致：正文里出现的每个结论句都要能对上一条 citation。
- 不调用任何发布接口（GitHub comment / API），仓库里也不要写发布函数。
- 若上游缺字段（如 A2 未实现），草稿要降级为“通用受理草稿”，不能抛异常。

## 六、验收标准

- [ ] `python3 run.py --only bug-001` 生成的草稿是追问句，`citations` 指向 `a2_evidence` 的缺件项。
- [ ] `python3 run.py --only sec-001` 不出公开草稿，`pending_confirmation` 含“走私密通道”。
- [ ] 草稿里无“下周 / 尽快 / 保证”这类承诺词，单测里有断言。
- [ ] 每条 `citations.source` 都能在 upstream 里定位到。
- [ ] `python3 -m unittest tests.test_a6_reply -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/reply_templates.md`、`data/fixtures/extra/a6_reply.json`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：六类模板骨架 + 一类真跑通，先提 PR 对结构 |
| 12-28 | v1：模板全量 + 引用 + 合规自检 + 10 条单测 |
| 12-30 | 联调：与 A2/A4/A5 字段对齐，修草稿质量问题 |

## 八、提交方式

分支 `feat/a6-reply-drafter`，提交前缀 `a6:`，PR 里贴 4 条样本草稿原文与单测输出。
