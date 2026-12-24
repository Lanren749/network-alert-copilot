# 开源社区贡献与 Issue 智能分诊（Open Issue Triage Copilot）

> F250117 班 · 多智能体综合项目 · 6 人团队 · agent 与 skill 全部自研

## 一、团队信息（按课程模板字段填写）

| 字段 | 内容 |
| --- | --- |
| 组号 | 第　组（按班级分组名单确认后填写） |
| 学号 | F25015437（组长）、F25011202、F25011522、F25011528、F25015421、F25016326 |
| 姓名 | 宋佳威（组长）、方帝斯、韩迪升、刘俊良、陈彦喆、雷子恒 |
| 组长 | 宋佳威 |
| 平台账号 | Lanren749（组长）、fangdisi070903-boop、SCP-10101、liulian1666、felix1919810、17386007248-lang |
| 项目名称 | 开源社区贡献与 Issue 智能分诊 |
| 项目功能描述 | 面向开源仓库维护者的多智能体分诊系统。issue 提交后自动走一条可回放的处理链：类型识别与路由 → 证据完整性核查 → 去重与关联 → 安全分诊 → 标签与负责人指派 → 对外回复草稿。全链路留痕，关键动作（安全类升级、对外发布回复）强制人在回路，认不出来的走兜底转人工。 |
| 代码仓地址 | https://github.com/Lanren749/issue-triage-copilot |
| 其他工作 | 编排底座与契约、可观测与回放、评测集与评分卡、联调与答辩（宋佳威）；仓库规范与 PR 评审（全员轮值，组长终审） |

### 分工表（对应模板“成员的子 agent（作用）”“成员的 skill（名称，描述）”“其他工作”三列）

| 学号 | 姓名 | 平台账号 | 成员的子 agent（作用） | 成员的 skill（名称，描述） | 其他工作 |
| --- | --- | --- | --- | --- | --- |
| F25015437 | 宋佳威（组长） | Lanren749 | **路由分诊 Agent**：读 issue 标题与正文，判定类型（bug / 需求 / 提问 / 文档 / 安全）与优先级，置信度不足或类型冲突时进兜底，不做任何猜测式指派 | `triage-router`：规则通道 + 关键词权重的双通道分类器，输出类型、置信度、候选类型和兜底原因，供编排层选路 | 编排底座（选路、条件跳转、超时降级）、AgentResult 契约、执行轨迹与回放、评测集与评分卡、合并与答辩 |
| F25011202 | 方帝斯 | fangdisi070903-boop | **去重与关联 Agent**：在当前仓库历史 issue / PR 里检索相似条目，判定是否重复、该关联哪几条，给出合并或关联建议 | `duplicate-linker`：标题 + 正文的关键词/字符 n-gram 相似度检索，输出 top-k 相似条目、相似度与判定阈值、重复结论 | 历史数据抓取脚本、相似度阈值标定、误判案例复盘 |
| F25011522 | 韩迪升 | SCP-10101 | **安全分诊 Agent**：识别安全类 issue，转私密通道处理，按严重度定 SLA 与升级路径，拦截会公开漏洞细节的输出 | `security-triage`：安全信号识别（漏洞关键词、影响面、复现条件），输出严重度、SLA 时限、是否升级、可公开字段白名单 | 安全处理手册、脱敏规则、越权与信息泄露的失败模式测试 |
| F25011528 | 刘俊良 | liulian1666 | **证据核查 Agent**：检查 issue 是否带够复现证据（步骤、版本、环境、日志），给出缺件清单与可复现性评分，决定是追问还是继续 | `repro-evidence-check`：四类证据的结构化抽取与完整性打分，输出缺件清单、追问要点、是否阻断后续流程 | 证据模板与追问话术库、缺件误判案例回收 |
| F25015421 | 陈彦喆 | felix1919810 | **回复草稿 Agent**：按类型与结论生成对外回复草稿，逐句引用依据，草稿一律不自动发布，等人工确认 | `reply-drafter`：模板化草稿生成 + 依据引用 + 语气与合规自检，输出草稿正文、引用列表、待人工确认项 | 回复模板库（六类）、语气与合规检查表、草稿可读性评审 |
| F25016326 | 雷子恒 | 17386007248-lang | **标签与负责人 Agent**：把结论映射成仓库标签体系，按模块与 CODEOWNERS 指派负责人，定优先级 | `label-owner-map`：模块识别 → 标签映射 → 负责人路由 → 优先级合成，输出标签集、负责人列表与指派依据 | 标签体系与 CODEOWNERS 映射表维护、标签冲突处理规则 |

## 二、项目背景与要解决的问题

开源仓库的 issue 区是维护者最大的时间黑洞：bug、需求、提问、文档问题、安全报告混在同一个列表里，维护者每天要花两小时人工分诊；安全类报告常常被当成普通问题拖上几周；同一个问题被反复开单，回复里引用的还是旧版本口径。

本项目把这段人工分诊拆成 6 个职责单一的 agent，由编排层按类型选路。每个 agent 都有独立的失败模式、权限边界和验收标准 —— 这也是它能单独交给一个人负责的原因。

## 三、编排模式：路由器 + 人在回路

```
issue 进来
   │
   ▼
[A1 路由分诊]──类型不确定/置信度<0.4──► 兜底：转人工，不指派
   │
   ├─ security ──► [A4 安全分诊] ──► [A5 标签负责人] ──► [A6 回复草稿(私密模板, 待确认)]
   │
   ├─ bug / question ──► [A2 证据核查] ──缺证据──► [A5] ──► [A6 追问草稿]
   │                          └──证据齐──► [A3 去重关联] ──► [A5] ──► [A6]
   │
   ├─ feature ──► [A3 去重关联] ──► [A5] ──► [A6]
   │
   └─ docs ──► [A5] ──► [A6]
```

规则层守边界：任何 agent 都不能直接对仓库写操作（打标签、发评论、关 issue），只能产出结构化建议；安全类与对外回复两处必须人点头。

## 四、目录结构

```
issue-triage-copilot/
├── README.md                     # 本文档：团队信息 + 架构
├── run.py                        # 离线演示入口：跑 fixture / 跑评测
├── data/
│   ├── fixtures/issues.json      # 演示用 issue 样本（含 8 类典型）
│   └── eval/cases.json           # 评测集：期望类型/标签/是否转人工
├── docs/
│   ├── contracts/                # 数据结构契约（JSON Schema）
│   │   ├── triage_request.schema.json
│   │   └── agent_result.schema.json
│   └── tasks/                    # 六份任务说明，一人一份
├── src/
│   ├── contracts.py              # 契约的 Python 实现（dataclass）
│   ├── orchestration/
│   │   ├── registry.py           # agent 注册表
│   │   └── router_flow.py        # 编排底座：选路 / 条件跳转 / 超时降级 / 留痕
│   └── agents/
│       ├── a1_router/            # 宋佳威  task: docs/tasks/00
│       ├── a2_evidence/          # 刘俊良  task: docs/tasks/01
│       ├── a3_duplicate/         # 方帝斯  task: docs/tasks/02
│       ├── a4_security/          # 韩迪升  task: docs/tasks/03
│       ├── a5_label_owner/       # 雷子恒  task: docs/tasks/04
│       └── a6_reply/             # 陈彦喆  task: docs/tasks/05
└── tests/test_flow.py            # 编排层单测，任何人改坏会立刻红
```

每个 agent 目录三件套：`agent.py`（实现 `run(req, ctx) -> AgentResult`）、`SKILL.md`（skill 名称、描述、输入输出、失败模式）、`tests/test_<id>.py`（自己的单测，成员自建）。

## 五、接口约定（全员共同遵守）

**输入**（编排层传给每个 agent）

```json
{
  "issue_id": "F25015437#sample-001",
  "repo": "Lanren749/issue-triage-copilot",
  "title": "升级到 0.3 后启动直接崩溃",
  "body": "按 README 安装，python run.py 直接报 ImportError ...",
  "author": "contributor-a",
  "labels": [],
  "created_at": "2026-12-24T10:00:00+08:00",
  "upstream": { "A1 的结果": "..." }
}
```

**输出**（每个 agent 必须返回同一个结构，字段含义见 `docs/contracts/agent_result.schema.json`）

```json
{
  "agent": "a2_evidence",
  "verdict": "needs_more_info",
  "confidence": 0.72,
  "evidence": ["正文未给出 Python 版本", "无完整报错栈"],
  "data": {},
  "handoff": "a5_label_owner",
  "requires_human": false,
  "error": null,
  "latency_ms": 3
}
```

- `verdict` 取值域由各 agent 在 SKILL.md 里声明，编排层只认调用链里约定的几个值（见 `router_flow.py` 顶部注释）。
- `handoff` 可以为 `null`（表示按路由表继续）或指定下一个 agent（条件跳转）。
- `requires_human=true` 会让最终报告整体标记为“待人工处理”，但流程不中断，便于一次看完。
- 回复草稿永不自动发布：报告里 `reply_gate` 恒为 `human`，由人工确认后才允许发布。
- 不允许 agent 之间直接 import 彼此，只能通过 `AgentResult.data` 传结构化结论。

## 六、协作规范

- 分支：`feat/a<N>-<短描述>`，例 `feat/a2-evidence-check`。
- 一个 agent 一个 PR，PR 里必须包含：改动说明、本地跑通的命令与输出、自己的单测结果。
- 提交信息：`a2: 补充证据完整性打分`（前缀是你负责的 agent 编号）。
- 只改自己目录 + 自己的 task 文档 + 自己的单测；`src/contracts.py`、`src/orchestration/*`、`README.md` 归组长，要改先提 issue 讨论。
- 不提交任何真实用户数据、密钥、`.env`；演示数据一律用 `data/fixtures` 里的脱敏样本。

## 七、里程碑

| 节点 | 内容 | 负责人 |
| --- | --- | --- |
| D0（12-24） | 选题冻结、仓库就绪、契约 v1、六份任务说明 | 宋佳威 |
| D+2（12-26） | 各 agent 骨架 + 样本数据跑通，输出结构对齐契约 | 全员 |
| D+3（12-28） | 各 agent v1 独立可运行，提第一个 PR | 全员 |
| D+4（12-30） | 联调：编排链路跑通评测集，缺陷修复 | 宋佳威 + 全员 |
| D+6（01-02） | 文档、演示、代码冻结 | 宋佳威 |

最终提交时间以老师通知为准，仓库内按上表推进。

## 八、本地运行

```bash
python3 run.py                 # 跑 8 条 fixture，打印执行轨迹与最终报告
python3 run.py --only sec-001  # 只跑一条
python3 run.py --json          # 输出机器可读结果
python3 run.py --eval          # 跑评测集，输出通过率
python3 -m unittest discover -s tests -v
```

只用 Python 3.10+ 标准库，不装依赖、不联网、不调用真实大模型（模型通道预留接口，演示走规则通道）。
