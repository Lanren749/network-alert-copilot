# 任务书 02 · 传输域研判 Agent（A3）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011202 |
| 姓名 | 方帝斯 |
| 平台账号 | fangdisi070903-boop |
| 负责的 sub-agent | `a3_transport` 传输域研判 Agent |
| skill 名称 | `transport-diagnosis` |
| 分支 | `feat/a3-transport-diagnosis` |
| 评审人 | 宋佳威（组长） |
| 截止 | v0.1：12-26；v1：12-28 23:59；联调修复：12-30 |

## 一、你负责什么

只做传输侧研判：看收光功率、误码率、保护倒换、链路闪断，判断事件卡是不是传输原因引起的，给出结论、依据，以及“怀疑跨域时嫌疑哪个网元”。

**你不做**：不判断无线原因、不自己下跨域结论、不重新压缩、不改拓扑数据。

## 二、为什么这个 agent 单独拆

- **失败方式不同**：它错是把无线退服的锅扣到传输头上，会让人去错误的机房。
- **权限不同**：只读传输侧设备与链路指标，看不到无线 KPI。
- **验收标准不同**：别人看结论，它看“是否守住不跨域下结论这条线”。

## 三、skill 规格：`transport-diagnosis`

| 项 | 内容 |
| --- | --- |
| 输入 | `batch.upstream["event"]` + 对应原始告警的 `kpi` + `data/topology.json`（链路两端/父子） |
| 输出 | `data = {domain, conclusion, basis, cross_domain_hint, needs_collect}` |
| 判定 | 指标齐全且越门限 → `ok`；缺 `rx_power`/`ber` → `degraded`；怀疑跨域 → `conflict` |
| 门限（起步值，你负责标定） | 收光功率 < -15dB 告警 / < -18dB 严重；BER > 1e-6；保护倒换 ≥1 次需说明 |
| 失败模式 | 只有 LOS 无光功率；倒换成功就降级；两端同码重复计数；反向嫁祸无线 |

**实现要点**

- 链路两端（`link_id` 相同）的告警只出一个结论，不重复判。
- `role=backup` 的告警说明主备关系，严重度按主用侧定。
- 怀疑跨域时填 `cross_domain_hint="gNB-0402"` 这类具体网元，不要写“可能有别的原因”。
- 门限放 `data/transport_thresholds.json`。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a3_transport/agent.py` | Python | 替换 v0 骨架，实现 `run(batch) -> AgentResult` |
| `src/agents/a3_transport/SKILL.md` | Markdown | 补门限表与链路判定规则 |
| `data/transport_thresholds.json` | JSON | 告警码 → 指标 → 门限 → 严重度 |
| `tests/test_a3_transport.py` | unittest | ≥10 用例：4 条失败模式 + 链路两端 + 保护倒换 |
| `data/alerts/extra/a3_transport.json` | JSON | 自造 5 条传输样本（含 1 条缺光功率、1 条跨域嫌疑） |
| `docs/cases/02-传输误判复盘.md` | Markdown | ≥3 条误判：反向嫁祸、漏判、重复计数各至少 1 条 |

## 五、接口约定

- 输出字段名固定：`conclusion`、`basis`、`cross_domain_hint`、`needs_collect`。
- `cross_domain_hint` 只在真有嫌疑时填，填了会让 A4 标记待会诊，别当免责声明用。
- 只读；不做倒换、不改路由、不重启单板、不写工单。
- 自己的样本放 `data/alerts/extra/a3_transport.json`。

## 六、验收标准

- [ ] `python3 run.py --json` 中链路事件（`LNK-771`）只出一条结论，含 `rx_power` 依据。
- [ ] mixed 事件（`EVT-03`）A3 给出传输侧结论，且 `cross_domain_hint` 指向 `gNB-0402` 或空。
- [ ] 缺光功率样本返回 `degraded` + `needs_collect` 非空。
- [ ] 保护倒换事件不被降级为 warning 定级。
- [ ] `python3 -m unittest tests.test_a3_transport -v` 全绿，用例数 ≥10。
- [ ] PR 只改自己目录、`data/transport_thresholds.json`、`data/alerts/extra/a3_transport.json`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：按告警码输出结论，先提 PR 对齐结构 |
| 12-28 | v1：门限表 + 10 条单测 + 复盘 |
| 12-30 | 联调：与 A2 对齐 mixed 事件口径，按 A4 反馈改嫌疑字段 |

## 八、提交方式

分支 `feat/a3-transport-diagnosis`，提交前缀 `a3:`，PR 里贴单测输出与链路事件结论。

## 九、卡住了找谁

- 契约/字段 → 宋佳威；跨域口径 → 韩迪升（A4）；无线对照 → 刘俊良（A2）
