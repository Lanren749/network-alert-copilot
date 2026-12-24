# skill: triage-router

- **agent**：`a1_router` 路由分诊 Agent
- **负责人**：宋佳威（F25015437 / Lanren749）
- **任务书**：`docs/tasks/00-songjiawei-a1-router.md`

## 描述

读 issue 标题与正文，判定类型（bug / feature / question / docs / security）与优先级，给出置信度与候选类型。置信度低于 0.40 或两类得分打平时，明确走兜底，禁止“猜一个最像的”。

## 输入

`TriageRequest`：`title` 权重 2，`body` 权重 1。

## 输出

```json
{
  "issue_type": "bug",
  "priority": "P1",
  "candidates": ["bug", "question"],
  "scores": { "bug": 6, "question": 2 }
}
```

`verdict` 固定为 `ok` 或 `unknown`；`unknown` 时必须带 `fallback_reason` 并 `requires_human=true`。

## 失败模式

1. 安全类被普通 bug 关键词淹没 → 安全信号单列，命中即优先；
2. 正文里有大量无关关键词（粘贴了整段日志）→ 权重分离，标题优先；
3. 中英混写 → 关键词表同时收中英文；
4. 两类打平 → 走兜底，不硬选。

## 权限边界

只读 issue 文本，不读用户资料，不写任何仓库状态。
