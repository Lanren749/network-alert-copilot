# 任务书 01 · 证据核查 Agent（A2）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011528 |
| 姓名 | 刘俊良 |
| 平台账号 | liulian1666 |
| 负责的 sub-agent | `a2_evidence` 证据核查 Agent |
| skill 名称 | `repro-evidence-check` |
| 分支 | `feat/a2-evidence-check` |
| 评审人 | 宋佳威（组长） |
| 截止 | v1：12-28 23:59；联调修复：12-30 |

## 一、职责

判断一条 bug / question 类 issue 是否带够复现证据（复现步骤、版本信息、运行环境、现象证据四类），输出缺件清单与可复现性评分，决定“继续分诊”还是“先追问提交者”。

## 二、为什么这个 agent 要单独拆

- **失败方式不同**：它错了会直接导致维护者白跑一趟（证据不足却放行），或把好 issue 追问到死（证据齐全却拦下）。
- **权限不同**：它是链路上唯一能“阻断后续环节”的 agent，有权把 a3 去重跳过。
- **验收标准不同**：别人看分类对不对，它看“缺件清单是否可执行”——每条缺件都要能让提交者照着补。

## 三、skill 规格：`repro-evidence-check`

| 项 | 内容 |
| --- | --- |
| 描述 | 四类证据的结构化抽取 + 完整性打分 + 追问要点生成 |
| 输入 | `TriageRequest.title/body`，`upstream["a1_router"].issue_type` |
| 输出 | `data = {missing_info, reproducibility, ask_list, blocking}` |
| 判定 | 四类全齐 → `verdict="ok"`；缺 ≥1 类 → `verdict="needs_more_info"`，`blocking=true`，`ask_list` 非空 |
| 评分 | `reproducibility` = 命中类别数 / 4，保留 2 位小数 |
| 失败模式 | 长文全是抱怨但无证据；截图链接打不开；引用别人的报错栈；空正文 |

**实现要点**

- 版本信息：正则找 `\d+\.\d+(\.\d+)?`、`v\d`、`commit`、`sha`、`0.3.1` 这类形态。
- 运行环境：`macos|windows|linux|ubuntu|python\s*3|node` 等；同时出现 OS 与运行时才算齐。
- 复现步骤：有序列表（`1.` `/` `- [ ]`）≥3 条，或含“步骤 / 复现 / reproduce”且有动作描述。
- 现象证据：`Traceback`、`Error:`、代码块 ```` ``` ````、日志行；只有图片链接不算。
- 追问话术：一类一条，中性句式，不写“请提供更多信息”这种空话。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a2_evidence/agent.py` | Python | 替换 v0 骨架，实现 `run(req) -> AgentResult` |
| `src/agents/a2_evidence/SKILL.md` | Markdown | 已给初稿，补阈值与判定表 |
| `tests/test_a2_evidence.py` | unittest | ≥10 用例，覆盖第三节 4 条失败模式 + 四类齐全/各缺一类 |
| `data/fixtures/extra/a2_evidence.json` | JSON | 自己造的 4 条样本（齐全 / 缺版本 / 缺现象 / 空正文） |
| `docs/cases/01-证据误判复盘.md` | Markdown | ≥3 条：判错的原因、改了哪条规则、回归结果 |
| `data/evidence_templates.md` | Markdown | 四类证据的模板与追问话术库，供 A6 引用 |

## 五、接口约定

- 只读 `title/body/labels/upstream`，禁止改 `TriageRequest`。
- 输出字段名固定：`missing_info`（list[str]，给报告和 A6 用）、`reproducibility`（float 0~1）、`ask_list`（list[str]，可直接发给提交者）、`blocking`（bool）。
- `verdict=needs_more_info` 会让编排层跳过 `a3_duplicate`，这是契约行为，不要在自己代码里改顺序。
- 不调用网络、不写仓库状态；样本数据一律脱敏。
- **禁止**在 `ask_list` 里索取个人隐私信息（手机号、身份证、内部工单号）。

## 六、验收标准

- [ ] `python3 run.py --only bug-001` 中 A2 返回 `needs_more_info`，缺件里有“现象证据/报错栈”。
- [ ] `python3 run.py --only bug-003` 中 A2 返回 `ok`（有版本、环境、步骤、Traceback）。
- [ ] 空正文样本不抛异常，返回 `needs_more_info` 且 `blocking=true`。
- [ ] `python3 -m unittest tests.test_a2_evidence -v` 全绿，用例数 ≥10。
- [ ] `python3 run.py --eval` 中 `bug-001` 轨迹不含 `a3_duplicate`。
- [ ] 自己的 PR 只改自己目录、自己测试、`data/fixtures/extra/a2_evidence.json`、自己的复盘文档。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：四类抽取跑通，输出结构对齐契约，先提 PR 让组长看结构 |
| 12-28 | v1：判定阈值定稿 + 10 条单测 + 追问话术库 |
| 12-30 | 联调修复：按组长反馈调误判，补复盘 |

## 八、提交方式

分支 `feat/a2-evidence-check`，提交信息前缀 `a2:`，PR 里贴 `python3 -m unittest tests.test_a2_evidence -v` 输出。
