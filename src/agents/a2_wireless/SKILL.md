# skill: wireless-diagnosis

- **agent**：`a2_wireless` 无线域研判 Agent
- **负责人**：刘俊良（F25011528 / liulian1666）
- **任务书**：`docs/tasks/01-liujunliang-a2-wireless.md`

## 描述

只看无线侧指标，判断事件卡里的告警是否由无线侧原因引起，输出域内结论与指标依据。**不跨域下结论**：怀疑是传输或核心网引起的，只标记嫌疑，交上层。

## 输入

`batch.upstream["event"]`（事件卡，含 `alert_ids`、`titles`、`ne`、`severity`）+ `batch.alerts`（按 `alert_ids` 取原始告警与 kpi）。

## 输出

```json
{
  "domain": "wireless",
  "conclusion": "射频单元驻波比越限导致 3 小区退服",
  "basis": ["vswr 3.4 > 门限 1.5", "同站 3 小区 active_users=0"],
  "needs_collect": [],
  "cross_domain_hint": null
}
```

- `verdict`：`ok`（结论可用）/ `degraded`（关键指标缺失，需采集）/ `conflict`（怀疑跨域）。
- `conclusion` 必须能指回具体 `basis`，没有依据就给 `degraded`，不要猜。

## 失败模式

1. 只有告警码、没有 KPI → `degraded`，`needs_collect` 写清要采哪些指标；
2. 事件卡是 `mixed`（跨域）→ 只对无线侧告警下结论，不评论传输侧；
3. 同一事件卡里有 7 条告警，其中 5 条是重复项 → 以主告警为主，不重复计权；
4. 遇到核心网告警混入 → 明确写“不在本域范围”，交上层。

## 权限边界

只读告警与指标；不确认告警、不做参数调整、不写任何网元状态。
