# 网络告警与故障处置（Network Alert Copilot）

> F250117 班 · 第 12 组 · 多智能体综合项目 · 6 人团队 · agent 与 skill 全部自研

## 一、团队信息（按课程模板字段填写）

| 字段 | 内容 |
| --- | --- |
| 组号 | 第 12 组 |
| 学号 | F25015437（组长）、F25011202、F25011522、F25011528、F25015421、F25016326 |
| 姓名 | 宋佳威（组长）、方帝斯、韩迪升、刘俊良、陈彦喆、雷子恒 |
| 组长 | 宋佳威 |
| 平台账号 | Lanren749（组长）、fangdisi070903-boop、SCP-10101、liulian1666、felix1919810、17386007248-lang |
| 项目名称 | 网络告警与故障处置 |
| 项目功能描述 | 面向网络运维值班场景的多智能体告警处置系统。一批原始告警进入后，先按 6 条主力规则压缩成事件卡并抑制告警风暴，再按专业域分派给无线域、传输域各自研判，跨域事件由两个域同时研判后交给根因关联环节判定是否同一根因，最后由通告环节定级、给升级路径、出通告草稿，复盘环节出时间线与压缩前后计数。全链路留痕可回放；断网、重启、割接、对外通告等处置动作一律人工执行，系统只给建议。 |
| 代码仓地址 | https://github.com/Lanren749/network-alert-copilot |
| 其他工作 | 编排底座与契约、压缩规则标定、可观测与回放、评测与联调、答辩（宋佳威）；仓库规范与 PR 评审（全员轮值，组长终审） |

### 分工表（对应模板“成员的子 agent（作用）”“成员的 skill（名称，描述）”“其他工作”三列）

| 学号 | 姓名 | 平台账号 | 成员的子 agent（作用） | 成员的 skill（名称，描述） | 其他工作 |
| --- | --- | --- | --- | --- | --- |
| F25015437 | 宋佳威（组长） | Lanren749 | **告警压缩 Agent**：把几十条原始告警按 6 条规则合并成事件卡，做风暴抑制，未命中规则的告警单独保留；兼层级编排底座 | `alarm-compress`：重复上报合并、同网元邻近合并、链路两端合并、主备伴生合并、风暴抑制、拓扑同根因合并，输出事件卡与压缩统计 | 编排底座（分层调度、超时降级、执行图留痕）、AgentResult 契约、评测检查、合并与答辩 |
| F25011528 | 刘俊良 | liulian1666 | **无线域研判 Agent**：只看无线侧指标（驻波比、发射功率、小区退服、时钟/同步），出域内结论，不跨域下判断 | `wireless-diagnosis`：按告警码与 KPI 门限做无线侧归因，输出结论、指标依据、待采集项 | 无线指标门限表、缺指标降级规则、误判复盘 |
| F25011202 | 方帝斯 | fangdisi070903-boop | **传输域研判 Agent**：只看传输侧（收光功率、误码、保护倒换、链路闪断），怀疑跨域时只上报嫌疑，不自己下跨域结论 | `transport-diagnosis`：光功率/误码门限判定 + 保护倒换识别，输出域内结论与跨域嫌疑网元 | 传输门限表、跨域嫌疑判定规则、误判复盘 |
| F25011522 | 韩迪升 | SCP-10101 | **跨域根因关联 Agent**：汇总各事件卡的域结论，按拓扑与时间窗判同一根因，登记域间冲突；冲突只上报不抹平 | `cross-domain-rootcause`：拓扑父子关系 + 时间窗 + 域结论一致性判定，输出根因分组与待会诊冲突 | 拓扑判定规则、冲突登记规范、跨域误并复盘 |
| F25015421 | 陈彦喆 | felix1919810 | **升级与通告草稿 Agent**：按事件严重度与影响面定级，给升级路径与通知对象，出通告草稿；草稿只写已确认事实，永不自动发送 | `escalation-notice`：等级映射（P1/P2/P3）+ SLA + 升级路径 + 通告模板 + 合规自检 | 通告模板库、等级判定表、通告事故复盘 |
| F25016326 | 雷子恒 | 17386007248-lang | **复盘与留痕 Agent**：根据压缩统计、事件卡、域结论与执行轨迹，出时间线、压缩率、SLA 缺口与后评估 | `incident-review`：压缩前后计数核对 + 时间线重建 + SLA 判定 + 留痕完整性检查 | 复盘模板、留痕字段规范、复盘质量评审 |

## 二、项目背景与要解决的问题

机房一屏告警，值班的人最先崩溃的不是“修不了”，而是“不知道先看哪条”。几十条告警里可能只有一条是真故障，其余是同一个根因刷出来的重复、邻近、主备伴生和风暴；等人工把关联想明白，半小时已经过去。

本项目把这段值班动作拆成 6 个职责单一的 agent，由层级编排层决定先压缩、再分域、后关联。每个 agent 都有独立的失败模式、权限边界和验收标准——这也是它能单独交给一个人负责的原因。

## 三、编排模式：层级式 + 人在回路

```
一批原始告警（40 条）
        │
        ▼
[L1 A1 告警压缩] ── 6 条规则 + 风暴抑制 ──► 事件卡（22 张，未命中 14 条单列保留）
        │
        ├─ domain=wireless ──► [L2 A2 无线域研判]
        ├─ domain=transport ─► [L2 A3 传输域研判]
        ├─ domain=mixed ─────► [L2 A2] + [L2 A3]（两个域同时研判）
        └─ domain=core/空 ───► 兜底：转人工会诊，不进专业域
        │
        ▼
[L3 A4 跨域根因关联] ── 拓扑 + 时间窗 ──► 根因分组 / 待会诊冲突
        │
        ▼
[L4 A5 升级与通告] ── 定级 P1/P2/P3 ──► 升级路径 + 通告草稿（不发送）
        │
        ▼
[L5 A6 复盘与留痕] ── 压缩前后计数、时间线、SLA、执行轨迹
```

规则层守边界：任何 agent 都不能对网元做写操作（确认告警、重启、断网、割接），只能产出结构化建议；通告与所有处置动作必须人点头。

## 四、目录结构

```
network-alert-copilot/
├── README.md                      # 本文档：团队信息 + 架构
├── run.py                         # 离线演示：跑批次 / 跑评测检查
├── data/
│   ├── alerts/
│   │   ├── batch-001.json         # 40 条原始告警（3 处真故障 + 噪声）
│   │   └── extra/                 # 各域自造样本（a2_wireless / a3_transport）
│   ├── compression_rules.json     # 6 条主力压缩规则的阈值与说明（A1 运行时读取）
│   ├── wireless_thresholds.json   # 无线告警码 → 指标 → 门限（A2）
│   ├── transport_thresholds.json  # 传输告警码 → 指标 → 门限（A3）
│   ├── topology.json              # 链路两端与父子网元关系（R3/R4/R6 与 A4 共用）
│   ├── escalation.json            # P1/P2/P3 等级与升级路径（A5）
│   └── eval/cases.json            # 评测期望值（9 项检查）
├── docs/
│   ├── contracts/                 # 数据结构契约（JSON Schema）
│   ├── tasks/                     # 六份任务说明，一人一份
│   ├── cases/                     # 各 agent 的误判/误并复盘
│   ├── 团队分工表.md               # 可直接抄进课程文档的分工表
│   └── 留痕字段规范.md             # A6 输出的留痕字段口径
├── src/
│   ├── contracts.py               # Alert / AlertBatch / AgentResult
│   ├── orchestration/
│   │   ├── registry.py            # agent 注册表
│   │   └── hierarchical_flow.py   # 层级编排：压缩→分域→关联→通告→复盘
│   └── agents/
│       ├── a1_compress/           # 宋佳威  task: docs/tasks/00
│       ├── a2_wireless/           # 刘俊良  task: docs/tasks/01
│       ├── a3_transport/          # 方帝斯  task: docs/tasks/02
│       ├── a4_rootcause/          # 韩迪升  task: docs/tasks/03（骨架待实现）
│       ├── a5_notice/             # 陈彦喆  task: docs/tasks/04（骨架待实现）
│       └── a6_review/             # 雷子恒  task: docs/tasks/05
└── tests/
    ├── test_flow.py               # 编排与契约单测，任何人改坏会立刻红
    ├── test_a1_compress.py        # A1 六条规则 + 配置化
    ├── test_a2_wireless.py        # A2 无线域研判
    ├── test_a3_transport.py       # A3 传输域研判
    └── test_a6_review.py          # A6 复盘与留痕
```

每个 agent 目录三件套：`agent.py`（实现 `run(batch) -> AgentResult`）、`SKILL.md`（skill 名称、描述、输入输出、失败模式）、自己的单测 `tests/test_a<N>_*.py`。

## 五、接口约定（全员共同遵守）

**输入**：`AlertBatch`（`docs/contracts/alert_batch.schema.json`）

```json
{
  "batch_id": "BATCH-20261224-AM",
  "window_start": "2026-12-24T09:00:00+08:00",
  "window_end": "2026-12-24T10:15:00+08:00",
  "alerts": [
    { "alert_id": "ALM-0001", "ne": "gNB-0217", "domain": "wireless", "alarm_code": "W-RRU-VSWR",
      "severity": "major", "raised_at": "2026-12-24T09:00:12+08:00", "kpi": { "vswr": 2.8 } }
  ],
  "upstream": { "a1_compress": { "events": [], "stats": {} }, "event": {} }
}
```

- `upstream["event"]` 是 L2 两个域 agent 读的事件卡（只看自己那一条，不要遍历全批）。
- `upstream["a1_compress"]`、`upstream["events"]`、`upstream["a4_rootcause"]`、`upstream["trace"]` 按层注入。

**输出**：`AgentResult`（`docs/contracts/agent_result.schema.json`）

```json
{
  "agent": "a2_wireless",
  "verdict": "ok",
  "confidence": 0.82,
  "evidence": ["驻波比 3.4 超门限 1.5", "同站 3 小区退服"],
  "data": { "conclusion": "射频单元驻波比异常导致小区退服", "basis": [], "needs_collect": [] },
  "requires_human": false
}
```

- `verdict` 只允许 `ok / degraded / conflict / escalate / unknown / error`。
- `degraded`（数据缺失）、`conflict`（域间冲突）、`escalate`（需升级）、`unknown`（兜底）都会让整单标记为待人工。
- 通告永不自动发送：报告里 `action_gate` 恒为 `human`。
- 不允许 agent 之间直接 import，只能通过 `AgentResult.data` 与 `upstream` 通信。

## 六、规模控制（本轮明确不做的事）

- 只做 **无线 + 传输** 两个专业域；核心网告警一律走兜底会诊，不新增第三个域 agent。
- 压缩规则只做 **6 条主力规则（R1~R6）**，不做规则自学习、不做跨批历史压缩。
- 素材只有 **40 条告警、3 处真故障**，噪声率约 70%，全部是自造脱敏数据。
- 不做真实网管对接、不做告警确认写回、不做自动处置。

## 七、协作规范

- 分支：`feat/a<N>-<短描述>`，例 `feat/a2-wireless-diagnosis`。
- 一个 agent 一个 PR，PR 里必须包含：改动说明、本地跑通命令与输出、自己的单测结果。
- 提交信息：`a2: 补充驻波比门限判定`（前缀是你负责的 agent 编号）。
- 只改自己目录 + 自己的 task 文档 + 自己的单测；`src/contracts.py`、`src/orchestration/*`、`README.md` 归组长，要改先提 issue。
- 不提交真实网元名、真实工单号、密钥；演示数据一律用 `data/alerts` 里的造数据。

## 八、里程碑

| 节点 | 内容 | 负责人 |
| --- | --- | --- |
| D0（12-24） | 选题冻结、仓库就绪、契约 v1、六份任务说明 | 宋佳威 |
| D+2（12-26） | 各 agent 骨架跑通，输出结构对齐契约 | 全员 |
| D+3（12-28） | 各 agent v1 独立可运行，提第一个正式 PR | 全员 |
| D+4（12-30） | 联调：全链路跑通 40 条批次，评测 9 项全过 | 宋佳威 + 全员 |
| D+6（01-02） | 文档、演示、代码冻结 | 宋佳威 |

最终提交时间以老师通知为准。

## 九、本地运行

```bash
python3 run.py                       # 跑 40 条告警，打印事件卡、分域结论与轨迹
python3 run.py --json                # 输出机器可读结果
python3 run.py --eval                # 跑 9 项评测检查
python3 -m unittest discover -s tests -v
```

只用 Python 3.10+ 标准库，不装依赖、不联网、不调用真实大模型。
