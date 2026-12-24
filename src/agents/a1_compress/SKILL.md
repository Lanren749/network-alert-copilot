# skill: alarm-compress

- **agent**：`a1_compress` 告警压缩 Agent
- **负责人**：宋佳威（F25015437 / Lanren749）
- **任务书**：`docs/tasks/00-songjiawei-a1-compress.md`

## 描述

把同一根因引发的几十条告警合并成事件卡，同时做风暴抑制；任何没命中规则的告警必须单独成卡保留，绝不丢弃。

## 六条主力规则

| 规则 | 名称 | 判定 | 窗口 |
| --- | --- | --- | --- |
| R1 | 重复上报合并 | 同网元 + 同告警码 | 600s |
| R2 | 同网元邻近合并 | 同网元 + 不同告警码 | 300s |
| R3 | 链路两端合并 | 同 `link_id`（两端设备各异） | 不限 |
| R4 | 主备伴生合并 | 同链路内 `role=primary` 与 `role=backup` 并存，保留主用 | 不限 |
| R5 | 风暴抑制 | 同一事件卡 ≥5 条且时间跨度 ≤60s，标 `storm=true` | 60s |
| R6 | 拓扑同根因合并 | 父子网元（`parent_ne`）且时间接近，可能跨域 | 600s |

## 配置化（v1）

阈值全部来自 `data/compression_rules.json` 的 `params` 段，代码里不再硬编码；文件缺失或字段不全自动退回内置默认值。

```json
{
  "R1": { "window_s": 600 },
  "R2": { "window_s": 300 },
  "R3": { "match": "link_id" },
  "R4": { "match": "role_primary_vs_backup" },
  "R5": { "window_s": 60, "min_alerts": 5 },
  "R6": { "window_s": 600, "kpi_tolerance_ratio": 3.0, "require_kpi": false }
}
```

**KPI 参与 R6**：父子网元 + 时间窗是合并的必要条件，KPI 用来判相关性强弱——两侧有同名数值型 KPI 且量级比 ≤ `kpi_tolerance_ratio` 记 `strong`，否则记 `weak`；没有 R6 的事件为 `null`。调阈值即可改变压缩行为，单测里有配置覆盖用例。

## 输出

`data` 固定为：

```json
{
  "events": [
    {
      "event_id": "EVT-01",
      "ne": "gNB-0217",
      "domain": "wireless",
      "severity": "critical",
      "raised_at": "2026-12-24T09:00:12+08:00",
      "primary_alert_id": "ALM-0001",
      "alert_ids": ["ALM-0001", "ALM-0002"],
      "rules": ["R1", "R2", "R5"],
      "storm": true,
      "duplicate_count": 2,
      "unmatched": false
    }
  ],
  "stats": {
    "raw": 40, "events": 22, "suppressed": 18,
    "unmatched_kept": 12, "storm_events": 1,
    "rule_hits": { "R1": 4, "R2": 6 }
  }
}
```

## 硬约束

1. **不丢告警**：所有 `alert_ids` 的总数必须等于 `raw`，这条是单测第一断言。
2. 未命中规则的事件卡必须带 `rules=["R0-未命中"]` 与 `unmatched=true`，交下游后仍要出现在报告里。
3. 跨域合并（R6）出来的事件卡 `domain="mixed"`，由编排层分派给两个专业域。
4. 只读告警流，不确认、不清除、不抑制上报源头。
