# skill: security-triage

- **agent**：`a4_security` 安全分诊 Agent
- **负责人**：韩迪升（F25011522 / SCP-10101）
- **任务书**：`docs/tasks/03-handisheng-a4-security.md`

## 描述

识别安全类 issue，判定严重度，转私密通道处理，定 SLA 与升级路径，并维护“可公开字段白名单”，拦截任何会公开漏洞利用细节的输出。

## 输入

`TriageRequest` + 上游 `a1_router` 的类型结论。

## 输出

```json
{
  "severity": "high",
  "sla_hours": 24,
  "private_channel": true,
  "public_fields": ["issue_url", "reporter_handle"],
  "escalate_to": "维护者安全邮箱",
  "redactions": ["复现脚本", "受影响版本区间"]
}
```

- `verdict`：`escalate`（一律升级，安全类不允许自动闭环）。
- `requires_human` 恒为 `true`。
- `public_fields` 之外的字段一律不得进入公开回复草稿。

## 失败模式

1. 提交者在正文直接贴了利用代码 → 脱敏后才能进草稿；
2. 安全报告伪装成普通 bug → 影响面（越权/数据泄露/远程执行）命中即升级；
3. 严重度判低导致 SLA 超时 → 单测里必须有“高危必须 ≤24h”的断言；
4. 无关的“安全”字眼（如“安全检查清单文档”）→ 不升级，交回普通链路。

## 权限边界

禁止对外发评论、禁止公开细节；只能产出内部工单与脱敏后的公开摘要。
