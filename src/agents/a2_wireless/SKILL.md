# skill: wireless-diagnosis

- **agent**：`a2_wireless` 无线域研判 Agent
- **负责人**：刘俊良（F25011528 / liulian1666）
- **任务书**：`docs/tasks/01-liujunliang-a2-wireless.md`

## 描述

只看无线侧指标，判断事件卡里的告警是否由无线侧原因引起，输出域内结论与逐条可复核依据。**不跨域下结论**：怀疑是传输/核心网/动力引起的，只标记嫌疑（`conflict`），交 A4 关联层。

## 输入

`batch.upstream["event"]`（事件卡，含 `alert_ids`、`titles`、`ne`、`severity`）+ `batch.alerts`（按 `alert_ids` 取原始告警与 kpi）。

## 输出

```json
{
  "domain": "wireless",
  "conclusion": "判定为无线侧原因：驻波比、在线用户数越限，小区退服有 active_users=0 佐证（仅无线侧）",
  "basis": ["vswr 3.4 > 2.5（gNB-0217 · W-RRU-VSWR · 3条重复上报取最大值）", "active_users 0 ≤ 0（gNB-0217 · W-CELL-OOS）"],
  "needs_collect": [],
  "cross_domain_hint": null
}
```

- `basis` 每条格式固定：`指标 值 比较符 门限（网元 · 告警码）`，禁止写“指标异常”这种没法复核的话。
- `conclusion` 一律以“（仅无线侧）”结尾，防止被当成跨域结论。
- `verdict`：`ok`（结论可用）/ `degraded`（关键指标缺失，需采集）/ `conflict`（怀疑跨域）/ `unknown`（无无线侧告警）。

## 门限表（数据在 `data/wireless_thresholds.json`，改门限改表不改代码）

| 指标 | 预警 | 告警 | 说明 |
| --- | --- | --- | --- |
| 驻波比 `vswr` | >1.5 | >2.5 | 任务书起步值 |
| 发射功率偏离 `tx_power_dev_db` | >2dB | >3dB | 只有绝对值时按标称 -6dBm 折算偏离 |
| 小区退服 `active_users` | — | ≤0 | `active_users=0` 即退服 |
| RRU/设备温度 `rru_temp_c` | >70℃ | >75℃ | 任务书起步值 |
| 时钟偏差 `clock_offset_us` | >1.0μs | >1.5μs | 缺失即 degraded |
| GPS 卫星数 `gps_satellites` | — | <4 | 同步受影响的佐证 |
| 通道不平衡 `channel_delta_db` | >1.5dB | >3dB | |
| 风扇转速 `fan_rpm` | — | >6000 | 散热类佐证 |

## 判定矩阵

| 情形 | verdict | confidence | 说明 |
| --- | --- | --- | --- |
| 指标齐全且有告警级越限 | `ok` | 0.65~0.92 | 结论指向无线侧原因 |
| 仅预警级越限 | `ok` | 0.4~0.6 | 疑似无线侧，建议观察 |
| 告警码声称故障但 KPI 未越限 | `ok` | 0.35 | 记“码与 KPI 不一致”，不硬归因 |
| 关键指标缺失且无任何越限证据 | `degraded` | 0.2 | `needs_collect` 非空，不猜 |
| 文本/拓扑/混入其他域告警有跨域嫌疑 | `conflict` | ≤0.7 | `cross_domain_hint` 非空，handoff 给 A4 |
| 节能等正常行为类 | `ok` | 0.85 | 不计入故障证据 |

判定优先级：跨域嫌疑 > 有指标证据 > 关键指标缺失 > 仅正常/不一致。

## 失败模式（对应 4 条专项单测）

1. 只有告警码、没有 KPI → `degraded`，`needs_collect` 写清要采哪些指标；
2. 事件卡是 `mixed`（跨域）→ 只对无线侧告警下结论，`conclusion` 含“仅无线侧”；
3. 同一事件卡里 7 条告警有 5 条重复 → 按 (ne, alarm_code) 去重取极值，不重复计权；
4. 遇到核心网告警混入 → 明确写“不在本域范围”，交上层。

## 权限边界

只读告警与指标；不确认告警、不做参数调整、不写任何网元状态；只读 `upstream["event"]`，不遍历整批事件卡（那是 A4 的活）。
