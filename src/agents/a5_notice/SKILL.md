# skill: escalation-notice

- **agent**：`a5_notice` 升级与通告草稿 Agent
- **负责人**：陈彦喆（F25015421 / felix1919810）
- **任务书**：`docs/tasks/04-chenyanzhe-a5-notice.md`

## 描述

按事件严重度、影响面与根因结论定升级等级（P1/P2/P3），给出升级路径与通知对象，生成对外通告草稿。草稿只写已确认事实，永不自动发送。

## 输入

`batch.upstream["events"]`（含域结论）+ `batch.upstream["a4_rootcause"]`（根因分组与冲突）+ `data/escalation.json`（等级与路径）。

## 输出

```json
{
  "level": "P1",
  "path": ["值班员", "值班经理", "无线网优", "传输维护", "值班经理复盘"],
  "notify": ["值班经理", "无线网优", "传输维护"],
  "draft": "【故障通告·P1】09:00 起 gNB-0217 射频单元驻波比越限，3 小区退服…",
  "pending_confirmation": ["是否对外发布", "定级是否正确"],
  "sla_minutes": 5
}
```

- `verdict` 恒为 `ok`；`requires_human` 不设，草稿不可发布由报告 `action_gate="human"` 表达。

## 失败模式

1. 存在未裁定冲突仍写“已定位根因” → 必须写“初步判断，待会诊确认”；
2. 把未确认的推测写进通告 → 合规自检拦截；
3. 承诺恢复时间（“30 分钟内恢复”）→ 不允许，通告只写已确认事实与已采取动作；
4. 定级低于严重度（critical 事件给 P2）→ 单测必须有断言。

## 权限边界

只写草稿；不发消息、不打电话、不改工单状态。
