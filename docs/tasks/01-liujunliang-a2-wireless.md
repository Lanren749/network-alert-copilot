# 任务书 01 · 无线域研判 Agent（A2）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011528 |
| 姓名 | 刘俊良 |
| 平台账号 | liulian1666 |
| 负责的 sub-agent | `a2_wireless` 无线域研判 Agent |
| skill 名称 | `wireless-diagnosis` |
| 分支 | `feat/a2-wireless-diagnosis` |
| 评审人 | 宋佳威（组长） |
| 截止 | v0.1：12-26；v1：12-28 23:59；联调修复：12-30 |

## 一、你负责什么

只做无线侧研判：拿到一张事件卡，看它的告警码和 KPI（驻波比、发射功率、小区退服、时钟/同步、温度），判断这个事件是不是无线侧原因引起的，给出结论、指标依据，以及“还缺哪些指标”。

**你不做**：不判断传输/核心网原因、不跨域下结论、不重新压缩告警、不改别人的事件卡。

## 二、为什么这个 agent 单独拆

- **失败方式不同**：它错是“把传输问题认成无线问题”，会让人抱着工具上错站。
- **权限不同**：只读无线侧指标；既不能看传输光功率，也不能确认告警。
- **验收标准不同**：别人看结论对不对，它看“每条结论有没有指标依据、缺指标时敢不敢说缺”。

## 三、skill 规格：`wireless-diagnosis`

| 项 | 内容 |
| --- | --- |
| 输入 | `batch.upstream["event"]`（事件卡）+ `batch.alerts` 里对应 `alert_ids` 的原始告警与 `kpi` |
| 输出 | `data = {domain, conclusion, basis, needs_collect, cross_domain_hint}` |
| 判定 | 指标齐全且超门限 → `ok`；关键指标缺失 → `degraded`；怀疑跨域 → `conflict` |
| 门限（起步值，你负责标定） | 驻波比 >1.5 告警 / >2.5 严重；发射功率偏离 >3dB；小区退服 `active_users=0`；RRU 温度 >75℃ |
| 失败模式 | 只有告警码没 KPI；mixed 事件卡；重复项重复计权；核心网告警混入 |

**实现要点**

- 先按 `alarm_code` 归类，再看 `kpi` 是否越门限，最后合成一句结论。
- `basis` 每条都要能被值班员复核，例如 `vswr 3.4 > 门限 1.5`，不要写“指标异常”。
- `mixed` 事件卡只对无线侧告警下结论，并在 `conclusion` 里注明“仅无线侧”。
- 门限表单独放 `data/wireless_thresholds.json`，别写死在代码里。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a2_wireless/agent.py` | Python | 替换 v0 骨架，实现 `run(batch) -> AgentResult` |
| `src/agents/a2_wireless/SKILL.md` | Markdown | 补门限表与判定矩阵 |
| `data/wireless_thresholds.json` | JSON | 告警码 → 指标 → 门限 → 严重度映射 |
| `tests/test_a2_wireless.py` | unittest | ≥10 用例：4 条失败模式 + 各告警码正例/反例 |
| `data/alerts/extra/a2_wireless.json` | JSON | 自造 5 条无线样本（含 1 条缺 KPI、1 条 mixed） |
| `docs/cases/01-无线误判复盘.md` | Markdown | ≥3 条误判：错因、改了什么门限、回归结果 |

## 五、接口约定

- 只读 `upstream["event"]`，不要遍历整批事件卡（那是 A4 的活）。
- 输出字段名固定：`conclusion`（str）、`basis`（list[str]）、`needs_collect`（list[str]）、`cross_domain_hint`（str|None）。
- `verdict=degraded` 会让整单标记待人工，所以只在**关键**指标缺失时才用，别滥用。
- 不调用网络、不写网元状态、不确认告警。
- 自己的样本放 `data/alerts/extra/a2_wireless.json`，不要改公共的 `batch-001.json`。

## 六、验收标准

- [ ] `python3 run.py --json | grep -A5 EVT-01` 中 A2 对风暴事件给出无线侧结论，`basis` 至少 2 条。
- [ ] mixed 事件（`EVT-03`）里 A2 只评论无线侧，`conclusion` 含“仅无线侧”。
- [ ] 缺 KPI 样本返回 `degraded` 且 `needs_collect` 非空。
- [ ] `python3 -m unittest tests.test_a2_wireless -v` 全绿，用例数 ≥10。
- [ ] `python3 run.py --eval` 仍 9/9（你改坏链路会被发现）。
- [ ] PR 只改自己目录、`data/wireless_thresholds.json`、`data/alerts/extra/a2_wireless.json`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：按告警码输出结论，先提 PR 让组长看结构 |
| 12-28 | v1：门限表定稿 + 10 条单测 + 误判复盘 ≥3 条 |
| 12-30 | 联调：按 A4 反馈调结论口径，补 mixed 处理 |

## 八、提交方式

分支 `feat/a2-wireless-diagnosis`，提交前缀 `a2:`，PR 里贴 `python3 -m unittest tests.test_a2_wireless -v` 输出和 3 条样本结论。

## 九、卡住了找谁

- 字段/契约问题 → 宋佳威
- 跨域判定口径 → 韩迪升（A4）
- 传输侧对照 → 方帝斯（A3）
