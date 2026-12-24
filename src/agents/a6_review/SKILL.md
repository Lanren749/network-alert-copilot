# skill: incident-review

- **agent**：`a6_review` 复盘与留痕 Agent
- **负责人**：雷子恒（F25016326 / 17386007248-lang）
- **任务书**：`docs/tasks/05-leizhiheng-a6-review.md`

## 描述

根据压缩统计、事件卡、域结论、升级结论与执行轨迹，生成复盘稿：时间线、压缩率、SLA 是否达标、留痕缺口。数据不全时标“数据不全”，不编造数字。

## 输入

`batch.upstream["a1_compress"].stats`、`batch.upstream["events"]`、`batch.upstream["a4_rootcause"]`、`batch.upstream["a5_notice"]`、`batch.upstream["trace"]`。

## 输出

```json
{
  "compression_ratio": 0.45,
  "timeline": [
    { "at": "2026-12-24T09:00:12+08:00", "what": "首条告警 ALM-0001 上报", "by": "A1" },
    { "at": "2026-12-24T09:00:44+08:00", "what": "EVT-01 风暴抑制", "by": "A1" }
  ],
  "sla_breaches": [],
  "gaps": ["EVT-21 无域结论，留痕缺一步"],
  "verdict_note": "P1 事件 SLA 5 分钟，首次通告在 3 分钟内生成，达标"
}
```

- `compression_ratio = 事件卡数 / 原始告警数`，保留两位小数。
- `gaps` 必须列出：没有域结论的事件、`error` 环节、`degraded` 结论。

## 失败模式

1. 上游缺 trace → `gaps` 写“轨迹缺失”，不猜耗时；
2. 事件卡没结论 → 计入 `gaps`，不影响其他统计；
3. 压缩率算成 0 或 1 而未说明 → 单测覆盖空批次；
4. 复盘只报喜不报缺口 → 验收要求 `gaps` 非空（当存在 degraded 时）。

## 权限边界

只读全链路数据；不改任何结论，不做归责判断。
