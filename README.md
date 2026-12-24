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
| 其他工作 | 编排底座与契约、压缩规则标定、可观测与回放、评测与联调、Web 控制台与部署运维、答辩（宋佳威）；仓库规范与 PR 评审（全员轮值，组长终审） |

### 分工摘要

完整分工（学号、平台账号、每个 skill 的名称/描述/边界、交付物、分支名）见 [docs/团队分工表.md](docs/团队分工表.md)，那份可直接抄进课程文档；这里只留摘要。

| 姓名 | 负责的 agent | 一句职责 |
| --- | --- | --- |
| 宋佳威（组长，F25015437） | A1 告警压缩 | 把几十条告警按 6 条规则压成事件卡并抑制风暴，未命中的单独保留；兼层级编排底座与接口契约 |
| 刘俊良（F25011528） | A2 无线域研判 | 只看无线侧指标判断是否无线原因，不跨域下结论 |
| 方帝斯（F25011202） | A3 传输域研判 | 只看光功率/误码/倒换/闪断，怀疑跨域只报嫌疑 |
| 韩迪升（F25011522） | A4 跨域根因关联 | 按拓扑与时间窗并组，域间冲突只登记不抹平 |
| 陈彦喆（F25015421） | A5 升级与通告 | 定级、给升级路径、出通告草稿且永不自动发送 |
| 雷子恒（F25016326） | A6 复盘与留痕 | 出时间线、压缩率、SLA 判定与留痕缺口，数据不全不编数字 |

非 agent 交付：**Web 控制台与部署**（`web/`、`deploy/`、`tests/test_web.py`、`docs/部署运维说明.md`）由宋佳威完成，
交付内容见 [docs/团队分工表.md](docs/团队分工表.md) 的「Web 化与部署交付物」。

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

对外形态只有一个入口：`python3 run.py`（命令行）与 Web 控制台（`web/app.py` → `web/service.py`）调用的都是同一个
`run_batch`，Web 层只做入参校验与渲染，没有第二套判定逻辑，也没有处置/发送接口。

## 四、目录结构

```
network-alert-copilot/
├── README.md                      # 本文档：团队信息 + 架构
├── run.py                         # 离线演示：跑批次 / 跑评测检查
├── requirements.txt               # Web 层依赖（命令行与单测只用标准库）
├── requirements-dev.txt           # 仅测试用（TestClient 的 HTTP 客户端）
├── data/
│   ├── alerts/
│   │   ├── batch-001.json         # 40 条原始告警（3 处真故障 + 噪声）
│   │   └── extra/                 # 各域自造样本（a2_wireless / a3_transport）
│   ├── compression_rules.json     # 6 条主力压缩规则的阈值与说明（A1 运行时读取）
│   ├── wireless_thresholds.json   # 无线告警码 → 指标 → 门限（A2）
│   ├── transport_thresholds.json  # 传输告警码 → 指标 → 门限（A3）
│   ├── topology.json              # 链路两端与父子网元关系（R3/R4/R6 与 A4 共用）
│   ├── escalation.json            # P1/P2/P3 等级与升级路径（A5）
│   ├── notice_templates.md        # 通告模板与禁用词清单（A5 读取）
│   └── eval/cases.json            # 评测期望值（9 项检查）
├── docs/
│   ├── contracts/                 # 数据结构契约（JSON Schema）
│   ├── tasks/                     # 六份任务说明，一人一份
│   ├── cases/                     # 各 agent 的误判/误并复盘
│   ├── 部署运维说明.md             # 单机部署、systemd、公网放行、排查
│   ├── 根因判定说明.md             # A4 并组依据与冲突登记口径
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
│       ├── a4_rootcause/          # 韩迪升  task: docs/tasks/03
│       ├── a5_notice/             # 陈彦喆  task: docs/tasks/04
│       └── a6_review/             # 雷子恒  task: docs/tasks/05
├── web/                           # 只读 Web 控制台（FastAPI + 原生前端）
│   ├── app.py                     # 路由：/ · /healthz · /api/batches · /api/analyze
│   ├── service.py                 # 入参校验 + 调用 run_batch（不复制判定逻辑）
│   └── static/                    # index.html / app.js / style.css
├── deploy/                        # 部署产物
│   ├── alert-copilot.service      # systemd 单元（8100，Restart=always）
│   ├── install.sh                 # 服务器端：venv + 依赖 + systemd
│   ├── deploy.sh                  # 本地：rsync + 远端安装 + 健康检查
│   └── start.sh                   # 前台启动（本地演示用）
└── tests/
    ├── test_flow.py               # 编排与契约单测，任何人改坏会立刻红
    ├── test_a1_compress.py        # A1 六条规则 + 配置化
    ├── test_a2_wireless.py        # A2 无线域研判
    ├── test_a3_transport.py       # A3 传输域研判
    ├── test_a4_rootcause.py       # A4 跨域根因关联
    ├── test_a5_notice.py          # A5 定级与通告合规
    ├── test_a6_review.py          # A6 复盘与留痕
    └── test_web.py                # Web 层：接口可用 + 界面绕不开治理规则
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

## 七、已知局限与演示口径

六个 agent 已全部接入并通过审查合并，下列是**设计选择或素材限制**，不是实现缺陷：

1. **通告永不自动发送**：`action_gate` 恒为 `human`，`notice_draft` 只是草稿，系统不提供发送入口（命令行与 Web 都没有）。
2. **SLA 在当前素材上必然判「未达标」**：A6 实测 P1 用时 4428 秒（首条告警 09:00:12 → 草稿可用 10:14:00，即演示批次跨度），超过 5 分钟门限，`sla_breaches` 如实记录一条。原因是 40 条素材被刻意铺在 75 分钟里以覆盖多类场景，**不是算法算错**；换一个 5 分钟内收敛的批次即判定达标。
3. **跨域演示只有一处**：`EVT-03`（OTN-3401 链路闪断 + 下挂 gNB-0402 退服）是素材里唯一的跨域故障，因此 `root_causes` 只有 `RC-01` 一条带跨域标签。
4. **核心网域不覆盖**：`domain=core` 的告警（如 `EVT-14`）一律走兜底转人工，本项目只做无线、传输两个专业域。
5. **数据为自造脱敏素材**：40 条告警、3 处真故障均为构造数据，未对接真实网管，也不含真实网元名与工单号。
6. **`decision=human` 是常态**：本批转人工由真实原因触发——`CF-01` 域间冲突未裁定、`EVT-07`/`EVT-09` 无线指标缺失降级、`EVT-14` 核心域兜底，不存在硬编码结果。
7. **Web 层没有登录鉴权**：定位是课程演示与内部只读看板，公网放行请按来源 IP 收敛，或由负责人在 1Panel 侧加一层认证（本项目不改 1Panel 配置）。
8. **Web 层不落库、不留历史**：每次请求现跑现渲染，不写盘、不归档上传内容；如需历史回放，用 `python3 run.py --json` 自行留存或接入既有日志系统。
9. **Web 与命令行同一入口**：`web/service.py` 只做入参校验后调用 `run_batch`，没有第二套判定逻辑；`tests/test_web.py` 会逐字段比对 Web 报告与 `run_batch` 结果，界面绕不开降级、冲突转人工、永不自动发送等规则。
10. **超时保险在 Web 线程内降级**：信号计时只能用于主线程，Web 在 worker 线程执行链路时自动跳过「超预算」这一道保险（异常兜底、契约校验、留痕照旧），因此 Web 端的超时保护依赖 uvicorn 侧配置而非信号。

## 八、协作规范

- 分支：`feat/a<N>-<短描述>`，例 `feat/a2-wireless-diagnosis`。
- 一个 agent 一个 PR，PR 里必须包含：改动说明、本地跑通命令与输出、自己的单测结果。
- 提交信息：`a2: 补充驻波比门限判定`（前缀是你负责的 agent 编号）。
- 只改自己目录 + 自己的 task 文档 + 自己的单测；`src/contracts.py`、`src/orchestration/*`、`README.md` 归组长，要改先提 issue。
- 不提交真实网元名、真实工单号、密钥；演示数据一律用 `data/alerts` 里的造数据。

## 九、里程碑

| 节点 | 内容 | 负责人 | 实际完成 |
| --- | --- | --- | --- |
| D0 | 选题冻结、仓库就绪、契约 v1、六份任务说明 | 宋佳威 | 12-24 |
| D+2 | 各 agent 骨架跑通，输出结构对齐契约 | 全员 | 12-24 |
| D+3 | 各 agent v1 独立可运行，提第一个正式 PR | 全员 | 12-24 |
| D+4 | 联调：全链路跑通 40 条批次，评测 9 项全过 | 宋佳威 + 全员 | 12-24 |
| D+5 | Web 控制台、服务器部署与公网访问、159 条测试全过 | 宋佳威 | 12-24 |
| D+6 | 文档、演示、代码冻结 | 宋佳威 | 12-24 |

原计划按 D0–D+6 跨两周排期，实际全组当日完成并合并，上表统一填实际合并日期；各 agent 的合并提交见
[docs/团队分工表.md](docs/团队分工表.md) 交付状态表。最终提交时间以老师通知为准。

## 十、本地运行

### 10.1 命令行（零依赖，只用标准库）

```bash
python3 run.py                       # 跑 40 条告警，打印事件卡、分域结论与轨迹
python3 run.py --json                # 输出机器可读结果
python3 run.py --eval                # 跑 9 项评测检查
python3 -m unittest discover -s tests -v   # 159 条单测（138 旧 + 21 Web）
```

### 10.2 Web 控制台（对外访问形态）

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt -r requirements-dev.txt   # 仅首次；dev 里只有测试用的 httpx
./deploy/start.sh                     # 前台启动，默认 127.0.0.1:8100
# 或：HOST=0.0.0.0 PORT=8100 ./deploy/start.sh
```

打开 `http://127.0.0.1:8100/`：选择仓库内置批次或上传一批告警 JSON → 点「运行处置链」→ 页面展示
事件卡、根因分组与冲突、升级定级与通告草稿、复盘时间线与压缩率/SLA、以及每个 agent 的执行轨迹。

接口（供脚本调用，与页面同一入口）：

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/healthz` | 健康检查，返回 agent 数与 `action_gate` |
| GET | `/api/batches` | 仓库内置批次列表（`data/alerts` 下） |
| GET | `/api/policy` | 治理规则与 agent 归属 |
| POST | `/api/analyze` | `{"batch": "batch-001.json"}` 或 `{"document": {...}}`，返回报告 + 运行元信息 |

```bash
curl -sS -X POST http://127.0.0.1:8100/api/analyze \
  -H 'Content-Type: application/json' -d '{"batch":"batch-001.json"}' | head -c 400
```

Web 层护栏：入参不合格（缺 `batch_id`、缺必填字段、时间非 ISO 8601、路径越界、超过 2000 条）直接 400
拒绝，不进链路；除 `/api/analyze` 外没有任何写接口，没有发送通告、确认告警、处置动作的入口。

## 十一、部署与运维（腾讯云单机）

演示环境：`root@124.220.162.201`，项目目录 `/opt/alert-copilot`，systemd 服务 `alert-copilot`，
监听 `0.0.0.0:8100`，独立 venv，开机自启 + `Restart=always`。

```bash
# 发布（本地执行，代码经 rsync 推到服务器并重启服务；KEY 必传，脚本不内置私钥路径）
KEY=/path/to/private_key HOST=root@124.220.162.201 ./deploy/deploy.sh

# 服务器上巡检
systemctl status alert-copilot
curl -sS http://127.0.0.1:8100/healthz
journalctl -u alert-copilot -n 100 -f
```

- **不碰**既有项目 `wms-mvp`（8000）与 1Panel（80/443/8090）：不改站点、不改反代、不动证书。
- 公网地址 `http://124.220.162.201:8100/` 已在安全组放行 TCP 8100 并实测通过（本机与外网 curl、浏览器均正常）；
  Web 层无鉴权，演示结束后建议把入站来源收窄到需要的 IP 段。
- 详细步骤、回滚、故障排查见 [docs/部署运维说明.md](docs/部署运维说明.md)。
