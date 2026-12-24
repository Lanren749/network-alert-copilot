# 任务书 04 · 升级与通告草稿 Agent（A5）

| 项 | 内容 |
| --- | --- |
| 学号 | F25015421 |
| 姓名 | 陈彦喆 |
| 平台账号 | felix1919810 |
| 负责的 sub-agent | `a5_notice` 升级与通告草稿 Agent |
| skill 名称 | `escalation-notice` |
| 分支 | `feat/a5-escalation-notice` |
| 评审人 | 宋佳威（组长） |
| 截止 | v0.1：12-26；v1：12-28 23:59；联调修复：12-30 |

## 一、你负责什么

按事件严重度、影响面和根因结论定升级等级（P1/P2/P3），给出升级路径与通知对象，生成对外通告草稿。草稿只写已确认事实，**永不自动发送**。

## 二、为什么这个 agent 单独拆

- **失败方式不同**：它错是把“未确认推测”当结论发出去，或承诺了做不到的恢复时间，属于对外事故。
- **权限不同**：它是链路唯一对外出口，必须受“人工执行”门槛约束，其他 agent 都没有对外表达能力。
- **验收标准不同**：别人看字段，它看“每句话有没有依据、有没有过度承诺、定级是否低于严重度”。

## 三、skill 规格：`escalation-notice`

| 项 | 内容 |
| --- | --- |
| 输入 | `upstream["events"]`（域结论）、`upstream["a4_rootcause"]`（根因与冲突）、`data/escalation.json` |
| 输出 | `data = {level, path, notify, draft, pending_confirmation, sla_minutes}` |
| 定级 | 有 critical / 业务中断 → P1；有 major → P2；仅 minor/warning → P3 |
| 通告只写 | 已确认现象、影响范围、已采取动作、下一步动作类别 |
| 失败模式 | 有冲突仍写“已定位”；写推测；承诺恢复时间；定级低于严重度 |

**实现要点**

- 草稿三段式：现象（时间 + 网元 + 现象）→ 影响（哪些业务/用户）→ 进展（已做什么、下一步做什么类别）。
- 有 `conflicts` 时开头必须写“初步判断，待会诊确认”。
- 禁用词自检：`预计 / 保证 / 一定 / 尽快恢复 / xx 分钟内恢复`，命中就改写。
- 草稿 120~200 字，不用感叹号，涉及网元用编号不用地名。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a5_notice/agent.py` | Python | 替换 v0 骨架，实现定级 + 路径 + 草稿 |
| `src/agents/a5_notice/SKILL.md` | Markdown | 补定级表与禁用词清单 |
| `data/notice_templates.md` | Markdown | P1/P2/P3 三套通告模板原文 |
| `tests/test_a5_notice.py` | unittest | ≥10 用例：4 条失败模式 + 三档定级 + 冲突态措辞 |
| `docs/cases/04-通告事故复盘.md` | Markdown | ≥3 条：过度承诺、定级过低、写了推测各至少 1 条 |

## 五、接口约定

- 输出字段名固定：`level`（P1/P2/P3）、`path`（list[str]）、`notify`（list[str]）、`draft`（str）、`pending_confirmation`（list[str]）、`sla_minutes`（int）。
- agent 自身不设 `requires_human`；不可自动发布由报告 `action_gate="human"` 表达。
- 只读上游结论，不重新判类型、不重新定根因。
- 不写任何发布/通知代码（不发邮件、不发群消息、不调 API）。

## 六、验收标准

- [ ] `python3 run.py --json` 中 P1 事件（`EVT-01` 或 `EVT-02`）`level="P1"`、`sla_minutes=5`。
- [ ] 通告草稿不含“预计/保证/尽快恢复”等词，单测有断言。
- [ ] 有 `conflicts` 时草稿含“待会诊确认”。
- [ ] 定级表与 `data/escalation.json` 完全一致。
- [ ] `python3 -m unittest tests.test_a5_notice -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/notice_templates.md`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：定级 + 模板骨架跑通，先提 PR 对齐字段 |
| 12-28 | v1：三套模板 + 禁用词自检 + 10 条单测 |
| 12-30 | 联调：与 A4 对齐冲突态措辞，与 A6 对齐时间线字段 |

## 八、提交方式

分支 `feat/a5-escalation-notice`，提交前缀 `a5:`，PR 里贴 3 条样本草稿原文与单测输出。

## 九、卡住了找谁

- 契约/字段 → 宋佳威；根因与冲突 → 韩迪升（A4）；时间线口径 → 雷子恒（A6）
