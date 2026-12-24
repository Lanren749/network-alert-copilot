# skill: cross-domain-rootcause

- **agent**：`a4_rootcause` 跨域根因关联 Agent
- **负责人**：韩迪升（F25011522 / SCP-10101）
- **任务书**：`docs/tasks/03-handisheng-a4-rootcause.md`
- **拓扑**：`data/topology.json`　**判定说明**：`docs/根因判定说明.md`　**误并复盘**：`docs/cases/03-根因误并复盘.md`

## 描述

汇总各事件卡的域结论，按**拓扑父子关系 + 时间窗 + 域结论一致性**三者并组判定是否同一根因，输出根因分组；两个域结论互相矛盾时只登记冲突并升级人工会诊，**绝不自动选一个抹平**。噪声事件（`R0-未命中`）永不入组，拓扑查不到网元只报缺口不猜层级。

## 输入

- `batch.upstream["events"]`（各事件卡，含 `event_id / ne / domain / alert_ids / rules / raised_at / judgements`）；缺失时退回 `batch.upstream["a1_compress"]["events"]`；
- `batch.alerts`：按 `alert_ids` 取原始告警，用于拿 `ne / domain / raised_at / link_id / parent_ne`；
- `data/topology.json`：`parent_child`（父子网元）与 `links`（链路端点）。只读。

`judgements[]` 由编排层从 A2/A3 结果裁剪而成，只有 `agent / verdict / confidence / conclusion` 四个字段，因此本 skill 判定「是否认本方根因」时只能读 `conclusion` 的措辞，见下文判定流程第 3 步。

## 输出

`data` 只有三个字段：`groups`（list）、`conflicts`（list）、`notes`（list[str]）。

```json
{
  "groups": [
    {
      "group_id": "RC-01",
      "event_ids": ["EVT-03"],
      "nodes": ["OTN-3401", "gNB-0402"],
      "domain_span": ["transport", "wireless"],
      "conclusion": "transport 侧 OTN-3401 为上游，wireless 侧 gNB-0402 为受影响方，同一事件卡内拓扑父子关系成立，判为同一根因（跨域）",
      "confidence": 0.66,
      "cross_domain": true,
      "basis": ["EVT-03 内部：gNB-0402 挂在 OTN-3401 下，同一事件卡内拓扑父子关系成立"],
      "domain_conclusions": [
        {"event_id": "EVT-03", "agent": "a2_wireless", "verdict": "conflict", "confidence": 0.6,
         "conclusion": "无线侧发现越限（在线用户数），但存在跨域嫌疑：……；本结论仅无线侧，不下跨域判断"},
        {"event_id": "EVT-03", "agent": "a3_transport", "verdict": "conflict", "confidence": 0.72,
         "conclusion": "OTN 网元 OTN-3401，链路 LNK-812 出现 链路闪断 9 次；判定为传输侧原因；同事件存在无线告警 gNB-0402，只报嫌疑不断言因果"}
      ]
    }
  ],
  "conflicts": [
    {
      "conflict_id": "CF-01",
      "event_ids": ["EVT-01", "EVT-02"],
      "agents": ["a2_wireless", "a3_transport"],
      "reason": "两域各认本方根因（gNB-0217 挂在 OTN-3301 下，时间差 288s）：a2_wireless「判定为无线侧原因…」/ a3_transport「…判定为传输侧原因」",
      "relation": {"parent": "OTN-3301", "child": "gNB-0217", "source": "topology.parent_child", "upstream": "OTN-3301"},
      "time_delta_s": 288,
      "decision": "human"
    }
  ],
  "notes": [
    "噪声事件（R0-未命中）14 个不参与并组，单列保留：EVT-06、EVT-07、……",
    "CF-01 待人工会诊：EVT-01、EVT-02；……；本环节只登记冲突，不选边、不并组",
    "存在 1 条未裁定冲突，整单转人工会诊（decision=human）"
  ]
}
```

字段约束：

| 字段 | 含义 | 约束 |
| --- | --- | --- |
| `groups[].group_id` | 根因组编号 `RC-NN` | 按组内首告警时间排序 |
| `groups[].event_ids` | 组内事件卡 | 噪声、兜底、冲突、数据不足的事件卡不得出现 |
| `groups[].nodes` | 参与网元 | 有父子关系时上游在前 |
| `groups[].domain_span` | 涉及专业域 | 跨域组必须同时含 `wireless` 与 `transport` |
| `groups[].conclusion` | 分组结论 | 跨域组写上游→受影响方方向；单事件组原样抄域结论，不改写 |
| `groups[].confidence` | 组内域结论置信度均值 | 0~1 |
| `groups[].cross_domain` | 是否跨域组 | 跨域组固定 `true`，显式标出 |
| `groups[].basis` | 并组依据 | 拓扑关系 + 时间差，逐条可复核 |
| `groups[].domain_conclusions` | 各域原结论 | 逐条保留，便于复盘时对齐 A2/A3 |
| `conflicts[]` | 未裁定冲突 | 只登记，**不选边、不并组** |
| `conflicts[].decision` | 冲突处置 | 恒为 `human` |
| `notes[]` | 待人工确认项 | 噪声单列、拓扑缺口、时间超窗、冲突待会诊都写这里 |

## 判定流程（三者并组）

1. **清洗**：`rules` 含 `R0-未命中`（或 `unmatched=true`）→ 噪声，单列 `notes`；`domain` 不属于无线/传输 → 兜底会诊；`judgements` 有 `degraded/escalate` 或无可用结论 → 数据不足。三类都不进并组。
2. **拓扑**：用 `data/topology.json` 的 `parent_child` 建「子→父」索引，并合并告警自带的 `parent_ne`。两张事件卡的网元之间存在父子或同挂同一父网元，才算拓扑关系成立。查不到（声明的上级或链路不在拓扑里、跨域事件网元无任何拓扑记录）→ 记 `notes` 并要求 `verdict="degraded"`。
3. **时间窗**：两张事件卡首告警时间差 ≤ `WINDOW_S=600`s 才算同一时段；超窗只写 `notes`，不并组。
4. **结论一致性**：结论里出现「判定为无线侧原因 / 判定为传输侧原因 / 疑似…原因」且**不含**「跨域嫌疑 / 只报嫌疑 / 不下跨域判断」的，视为「认本方根因」。两域都认本方根因 → 真矛盾 → 登记 `conflicts`，两张卡都不进 `groups`；只有一方认、另一方已声明跨域边界（A2/A3 的 `cross_domain_hint` 口径）→ 可按拓扑方向并成跨域组。
5. **成组**：拓扑成立 + 时间窗内 + 不互否 → 并查集合并；单张事件卡无跨域相关事件时按单事件成组（结论原样抄域结论）。跨域组结论只写「上游为谁、受影响方为谁」，域内成因仍以 `domain_conclusions` 为准。

判定优先级：`conflict`（有未裁定冲突）> `degraded`（拓扑缺口）> `ok`。

## 冲突登记规范

- **只登记真矛盾**：同一父子关系、同一时间窗内，两域各认本方根因。措辞差异、置信度高低、一方 `degraded` 都不算冲突。
- **不选边**：`conflicts[].reason` 只陈述两域原话与拓扑/时间依据，不写「应该信谁」「疑似 A 正确」。
- **不并组**：冲突涉及的事件卡不进 `groups`，避免把未裁定矛盾包装成根因。
- **不降级成 note**：只要存在未裁定冲突，`verdict="conflict"`、`requires_human=true`，整单转人工会诊。
- **可追溯**：`conflict_id / event_ids / agents / relation / time_delta_s / decision` 六项齐全，复盘可按 ID 回放。

## verdict 取值

| verdict | 触发条件 | requires_human | handoff |
| --- | --- | --- | --- |
| `ok` | 无冲突、无拓扑缺口，分组可用 | false | `a5_notice` |
| `conflict` | 存在未裁定的域间冲突，整单转人工会诊 | true | null（停在人工） |
| `degraded` | 拓扑查不到网元/链路，`notes` 指名缺哪个 | true | null（停在人工） |
| `unknown` | 上游没有事件卡，无可关联数据 | true | null |

## 失败模式与处理

| 失败模式 | 现象 | 处理 |
| --- | --- | --- |
| 父子关系成立但时间超窗 | 同父子关系、首告警差 > 600s | 不并组，`notes` 写「时间差 Xs 超过 600s 窗口」 |
| 两域各认本方根因 | 同一父子关系、时间窗内，两域结论都写「判定为…侧原因」 | 只登记 `conflicts`，两卡都不入组，整单转人工 |
| 拓扑查不到网元 | 声明的上级网元/链路不在 `topology.json`，或跨域事件网元无拓扑记录 | `verdict=degraded`，`notes` 指名网元/链路，绝不凭命名猜层级 |
| 噪声被强行入组 | `rules=["R0-未命中"]` 的事件卡与故障卡拓扑相关 | 噪声在清洗阶段单列，永不入组（单测覆盖） |
| 数据不足的事件卡被凑数 | 域结论 `degraded`/无可用结论 | 单独 `notes`「未并入任何根因组，待补采」 |
| 单域事件被并成跨域组 | 两卡同域、仅网元相邻 | 同域并组是 A1 压缩的职责，A4 只做跨域，不重复 |

## 权限边界

只读事件卡、域结论与拓扑；不重做域研判、不改别人的 `conclusion`、不下处置动作（重启 / 断网 / 割接 / 倒换指令一概不出）、不确认告警、不写工单。冲突与拓扑缺口一律交人工会诊。

## 自测

```bash
python3 -m unittest tests.test_a4_rootcause -v          # 23 条用例
python3 run.py --json | grep -A6 '"RC-01"'               # EVT-03 跨域组
python3 run.py --json | grep -c '"CF-01"'                # 冲突登记
```
