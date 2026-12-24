# skill: transport-diagnosis

- **agent**：`a3_transport` 传输域研判 Agent
- **负责人**：方帝斯（F25011202 / fangdisi070903-boop）
- **任务书**：`docs/tasks/02-fangdisi-a3-transport.md`
- **门限表**：`data/transport_thresholds.json`　**拓扑**：`data/topology.json`

## 描述

只看传输侧（收光功率、误码率、保护倒换、链路闪断），判断事件卡是否由传输原因引起。输出域内结论、指标依据、需要补采的指标，以及怀疑跨域时的嫌疑网元；**不判断无线原因，不下跨域结论**。

## 输入

`batch.upstream["event"]`（事件卡，只看自己这一条）+ `batch.alerts` 中 `alert_ids` 命中的原始告警 + `data/topology.json`（链路两端、父子关系）。

事件卡缺失时（单测直调）退回整批传输告警，行为一致。

## 输出

```json
{
  "domain": "transport",
  "conclusion": "OTN 网元 OTN-3301、OTN-3302，链路 LNK-771 出现 链路信号丢失（T-LOS）、收光功率劣化、保护倒换 2 次（最低收光功率 -18.4dBm）；判定为传输侧原因，保护倒换已生效但等级不因此下调",
  "basis": [
    "收光功率 -18.4dBm ≤ 严重门限 -18dBm",
    "保护倒换 2 次，业务已切至备用侧；倒换成功不降低等级",
    "链路 LNK-771 两端（OTN-3301 主用 / OTN-3302 备用）同报，按同链路口径只出一条结论"
  ],
  "cross_domain_hint": null,
  "needs_collect": [],
  "severity_hint": "critical",
  "link_id": "LNK-771",
  "alerts_seen": 5
}
```

字段说明：

| 字段 | 含义 | 约束 |
| --- | --- | --- |
| `conclusion` | 一句话域内结论 | 不写跨域因果，不写处置动作 |
| `basis` | 指标依据（门限、倒换、合并口径） | 至少 1 条，取自本事件告警 |
| `cross_domain_hint` | 跨域嫌疑网元 | 只在真有嫌疑时填具体网元；填了会让 A4 标待会诊 |
| `needs_collect` | 缺失、需补采的指标 | `degraded` 时必须非空 |
| `severity_hint` | 建议等级（critical/major/minor/warning） | 只抬不降；最终定级由 A5 决定 |
| `link_id` | 本次结论对应的链路 | 无链路告警时为 `null` |
| `alerts_seen` | 参与研判的传输告警条数 | 用于复盘核对 |

`verdict` 取值与触发条件：

| verdict | 触发条件 | requires_human |
| --- | --- | --- |
| `ok` | 指标齐全（或本类告警不需要该指标），结论可用 | false |
| `degraded` | 缺 `rx_power_dbm` 或 `ber`，无法下最终判定 | true |
| `conflict` | 同一事件卡内出现无线告警，怀疑跨域 | true |
| `unknown` | 事件卡内没有传输域告警 | true |

## 门限表（起步值，v1.0）

| 指标 | 告警门限 | 严重门限 | 方向 |
| --- | --- | --- | --- |
| 收光功率 `rx_power_dbm` | ≤ -15 dBm | ≤ -18 dBm | 越低越差 |
| 误码率 `ber` | ≥ 1e-6 | ≥ 1e-5 | 越高越差 |
| 保护倒换 `switch_times` | ≥ 1 次需说明 | ≥ 3 次 | 越高越差 |
| 链路闪断 `flap_times` | ≥ 5 次 | ≥ 10 次 | 越高越差 |

`severity_hint` 取「告警自带等级」与「门限推算等级」中更严重的一个，因此保护倒换成功不会把 critical 降成 warning。

## 判定规则

1. **指标完整性**：按告警码的 `requires` 核对。`T-LOS`/`T-OTDR-*` 需要 `rx_power_dbm`，`T-BER-HIGH` 需要 `ber`；同事件里其他告警补齐了指标就算齐全（典型：LOS 无 kpi + 光功率劣化告警带 -18.4dBm）。
2. **链路两端合并**：`link_id` 相同的告警只出一条结论，主用端定等级；同网元同码重复上报只计一次，`basis` 写明合并条数。
3. **保护倒换**：只写「已切至备用侧」，不改 `severity_hint`，不写倒换指令。
4. **跨域嫌疑**：事件卡内出现无线告警时才可能填 `cross_domain_hint`；优先选拓扑上与传输网元有父子关系的那个无线网元，且结论只写「只报嫌疑不断言因果」。
5. **设备/同步类告警**（风扇、电源、License、时钟、单板复位）：不属于光层/误码，不因缺 `rx_power`/`ber` 判 `degraded`。
6. **只读**：输出中不出现重启、断网、割接、下发等处置动作。

## 失败模式与处理

| 失败模式 | 现象 | 处理 |
| --- | --- | --- |
| 只有 LOS 没有光功率 | `T-LOS` 且无 `rx_power_dbm` | `degraded` + `needs_collect=["rx_power_dbm"]` |
| 只有误码告警没有 BER 值 | `T-BER-HIGH` 且无 `ber` | `degraded` + `needs_collect=["ber"]` |
| 倒换成功就降级 | 看到 `T-PROT-SWITCH` 就判 warning | 取最严重等级，倒换只作依据 |
| 两端同码重复计数 | 主用/备用各报一次 | 按 `link_id` 合并为一条结论 |
| 反向嫁祸无线 | 无线退服时断言「传输导致」 | 只填 `cross_domain_hint`，`verdict=conflict` |

## 权限边界

只读传输设备与链路指标；不做倒换、不改路由、不重启单板、不写工单、不确认告警。所有处置动作由人工执行。

## 自测

```bash
python3 -m unittest tests.test_a3_transport -v   # 17 条用例
python3 run.py --json | grep -A4 EVT-02          # 链路事件只出一条结论
```
