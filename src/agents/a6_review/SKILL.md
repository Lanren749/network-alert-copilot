# skill: incident-review

- **agent**：`a6_review` 复盘与留痕 Agent
- **负责人**：雷子恒
- **任务书**：`docs/tasks/05-leizhiheng-a6-review.md`
- **版本**：v1

## 描述与操作顺序

只读上游压缩统计、事件卡、域结论、根因分组、升级结论和执行轨迹；先核对计数，再检查留痕完整性，重建可证实的时间线，最后判定 SLA。缺失信息明确标记“数据不全”，不补造数据。

## 输入和来源

| 输入 | 用途 |
| --- | --- |
| `batch.alerts` | 原始告警数、成员 ID、最早上报时间 |
| `upstream["a1_compress"].stats`、`events` | A1 的原始数、卡数、事件成员 |
| `upstream["events"]` | 带专业域判定的事件卡 |
| `upstream["a4_rootcause"]` | 根因组和尚未裁定的冲突 |
| `upstream["a5_notice"]` | 等级、草稿、SLA（如提供）及可用时间（联调可选字段） |
| `upstream["trace"]` | 执行顺序、agent、scope、判定、耗时和可选绝对时间 |
| `data/escalation.json`、`data/topology.json` | 教学 SLA 门限与拓扑完整性参考，只读 |

## 指标口径与输出

字段名和类型固定：

| 字段 | 说明 |
| --- | --- |
| `compression_ratio` (float/null) | 事件卡数 ÷ 原始告警数，保留两位；非减少率。计数与原始列表、两份事件列表不符，或成员遗漏/重复、分母为零时返回 null、写 gaps。 |
| `timeline` (list) | 每项仅 `{at, what, by}`；by 为 agent id。at 是明确的带时区时间；无时间的节点 at=null，保留轨迹顺序，说明不能确定其绝对时刻。已知时间按实际先后排序。 |
| `sla_breaches` (list) | 只登记已经验证超期的项目；未知不能当作达标，必须查看 verdict_note/gaps。 |
| `gaps` (list[str]) | 缺计数、轨迹、域结论、拓扑记录、error/degraded 等不确定状态逐项列出。 |
| `verdict_note` (str) | SLA 达标、未达标或“无法判定（数据不全）”，并提示其他留痕缺口。 |

### SLA

现有 A5 是批级定级，不推断事件级 SLA。起点是批次中**最早的原始告警**（全部告警时间需有效）；终点是 A5 草稿有明确记录的生成/可用时间，而非人工发送时间或恢复时间。门限以 `data/escalation.json` 为准（P1 5、P2 15、P3 240 分钟），A5 门限若提供必须一致。

优先读取 A5 `draft_generated_at` 或 `generated_at`，两者若同时提供可核对一致性；否则在确有草稿且唯一 A5 轨迹为 ok 时读取其 `finished_at` / `ended_at`（约定代表草稿可用时刻）。没有上述带时区记录、时间倒序、等级缺失或配置冲突：不可判定。绝不使用 `latency_ms`、系统当前时间、批次结束时间或猜测时长。等于门限为达标，超过为未达标，按秒比较，不提前四舍五入。

编排层 trace 目前只有耗时 `latency_ms`、没有绝对时间；A4/A5 已在正常路径产出根因分组、定级与草稿，但字段缺失时仍按保守降级处理，不伪造已完成的跨域并组、定级或 SLA 达标。联调字段建议见 `docs/留痕字段规范.md`。

## 失败模式及权限边界

- 空批次或计数不一致：压缩率 null，显式留痕。
- 缺轨迹、缺绝对时间、无域结论、缺拓扑、error/degraded：gaps 不能省略，仍输出有来源的部分结果。
- 未能判定的 SLA 不添加虚假超期项，也不宣称达标。
- 已确认超期或存在 gaps 时 `requires_human=true`；有缺口则 verdict=degraded，否则超期为 escalate，否则 ok。confidence 仅表示本次数据完整性（0/1），不是事故概率。
- 不重算规则、不编辑上游对象、不修改或裁定域结论、不自动处置、不发通告、不做个人归责。
