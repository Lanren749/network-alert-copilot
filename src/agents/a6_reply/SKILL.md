# skill: reply-drafter

- **agent**：`a6_reply` 回复草稿 Agent
- **负责人**：陈彦喆（F25015421 / felix1919810）
- **任务书**：`docs/tasks/05-chenyanzhe-a6-reply.md`

## 描述

按类型与上游结论生成对外回复草稿，逐句给出依据引用，做语气与合规自检。草稿一律不自动发布，等人工确认。

## 输入

`TriageRequest` + `upstream`（A2 缺件清单、A3 重复结论、A4 脱敏结果、A5 标签与负责人）。

## 输出

```json
{
  "body": "感谢反馈。我们已确认这是 CLI 模块的问题，需要补充 Python 版本与完整报错栈……",
  "citations": [
    { "sentence": "需要补充 Python 版本", "source": "a2_evidence.missing_info[0]" }
  ],
  "pending_confirmation": ["负责人指派是否正确", "是否需要 @ 提交者"]
}
```

- agent 自身不设 `requires_human`（草稿生成不需要人接管分诊）；不可自动发布这一点由报告的 `reply_gate="human"` 表达。
- 安全类 issue 的草稿只能用 `a4_security.public_fields` 允许的内容。

## 失败模式

1. 缺件追问写成指责语气 → 模板固定为中性句式；
2. 承诺修复时间（“下周一定修”）→ 合规检查拦截，不给时间承诺；
3. 引用了不存在的依据 → 每条 `citations` 必须能指回 upstream 的具体字段；
4. 安全类草稿泄露复现脚本 → 直接判失败，草稿置空并升级。

## 权限边界

只生成草稿文本，不调用任何发布接口。
