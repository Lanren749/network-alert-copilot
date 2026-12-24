# skill: transport-diagnosis

- **agent**：`a3_transport` 传输域研判 Agent
- **负责人**：方帝斯（F25011202 / fangdisi070903-boop）
- **任务书**：`docs/tasks/02-fangdisi-a3-transport.md`

## 描述

只看传输侧（收光功率、误码、保护倒换、链路闪断），判断事件卡是否由传输原因引起。怀疑跨域时只上报嫌疑网元，不自己下跨域结论。

## 输入

`batch.upstream["event"]` + `batch.alerts` 中对应的原始告警；拓扑参考 `data/topology.json`（链路两端、父子关系）。

## 输出

```json
{
  "domain": "transport",
  "conclusion": "OTN-3301 收光功率劣化至 -18.4dB，链路 LNK-771 信号丢失并已保护倒换",
  "basis": ["rx_power -18.4dB < 门限 -15dB", "同链路两端均报 T-LOS"],
  "cross_domain_hint": null,
  "needs_collect": []
}
```

- `verdict`：`ok` / `degraded`（缺 `rx_power` 或 `ber`）/ `conflict`（怀疑跨域，`cross_domain_hint` 填嫌疑网元）。

## 失败模式

1. 只有 LOS 没有光功率 → `degraded`，先要指标再下结论；
2. 保护倒换已发生但业务未中断 → 严重度按主告警定，不因倒换成功就降级；
3. 链路两端都报同码 → 合并后的同一事件只记一次结论；
4. 上游是无线退服、本域看到闪断 → 填 `cross_domain_hint`，不要断言谁引起谁。

## 权限边界

只读；不做倒换、不改路由、不重启单板。
