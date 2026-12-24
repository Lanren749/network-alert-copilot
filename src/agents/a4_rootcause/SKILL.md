# skill: cross-domain-rootcause

- **agent**：`a4_rootcause` 跨域根因关联 Agent
- **负责人**：韩迪升（F25011522 / SCP-10101）
- **任务书**：`docs/tasks/03-handisheng-a4-rootcause.md`

## 描述

汇总所有事件卡的域结论，按拓扑父子关系与时间窗判断是否同一根因，输出根因分组；发现两个域结论互相矛盾时只登记冲突并升级会诊，**绝不自动选一个抹平**。

## 输入

`batch.upstream["a1_compress"]`（事件卡）+ `batch.upstream["events"]`（带 `judgements` 的事件列表）+ `data/topology.json`。

## 输出

```json
{
  "groups": [
    {
      "group_id": "RC-01",
      "event_ids": ["EVT-03"],
      "nodes": ["OTN-3401", "gNB-0402"],
      "domain_span": ["transport", "wireless"],
      "conclusion": "传输链路 LNK-812 闪断引起下挂基站小区退服",
      "confidence": 0.86
    }
  ],
  "conflicts": [
    { "event_ids": ["EVT-07"], "agents": ["a2_wireless", "a3_transport"], "reason": "两域各自认定本方为根因" }
  ],
  "notes": ["EVT-05 数据不足，未并入任何根因组"]
}
```

- `verdict`：`ok` / `conflict`（有未裁定冲突）/ `degraded`（关键节点缺拓扑）。

## 失败模式

1. 父子关系成立但时间差超出窗口 → 不并组，写进 `notes`；
2. 两域结论矛盾 → 只登记 `conflicts`，不并组；
3. 拓扑里查不到某网元 → 标 `degraded`，不要凭网元命名猜层级；
4. 把无关的噪声告警强行并进根因组 → 单测必须覆盖“噪声不得入组”。

## 权限边界

只读事件卡、域结论、拓扑；不重新做域研判，不改别人的结论。
