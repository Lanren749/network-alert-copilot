# skill: label-owner-map

- **agent**：`a5_label_owner` 标签与负责人 Agent
- **负责人**：雷子恒（F25016326 / 17386007248-lang）
- **任务书**：`docs/tasks/04-leizhiheng-a5-label-owner.md`

## 描述

把上游结论映射成仓库既有标签体系，按模块与 CODEOWNERS 指派负责人，合成优先级。只产出建议，不实际打标签。

## 输入

`TriageRequest` + `upstream`（`a1_router`、`a2_evidence`、`a3_duplicate`、`a4_security` 的结论）。

## 输出

```json
{
  "labels": ["type/bug", "area/cli", "needs-repro"],
  "owners": ["@liulian1666"],
  "priority": "P1",
  "basis": ["标题命中 cli 模块关键词", "A2 判定缺复现步骤 → needs-repro"]
}
```

- 标签必须来自 `data/labels.json` 的词表，不允许自造标签。
- 找不到负责人时 `owners` 为空并 `requires_human=true`，不能随便指一个人。

## 失败模式

1. 一个 issue 命中多个模块 → 取最长匹配，其余进 `basis` 说明；
2. 标签词表里没有对应项 → 只在 `basis` 记录，不自造；
3. CODEOWNERS 指向已离队账号 → 回退到模块 owner，并标记待更新；
4. 安全类 issue 被普通标签覆盖 → 安全标签优先级最高，必须保留。

## 权限边界

只读 `data/labels.json`、`data/codeowners.json`，不调用 GitHub 写接口。
