# skill: duplicate-linker

- **agent**：`a3_duplicate` 去重与关联 Agent
- **负责人**：方帝斯（F25011202 / fangdisi070903-boop）
- **任务书**：`docs/tasks/02-fangdisi-a3-duplicate.md`

## 描述

在当前仓库历史 issue / PR 中检索与新 issue 相似的条目，判定是否重复，并给出应当关联的条目与理由。只做检索与建议，不关闭、不合并。

## 输入

`TriageRequest`（`title`、`body`、`labels`）+ 历史数据 `data/history/issues.json`（负责人自建抓取脚本产出，脱敏）。

## 输出

```json
{
  "duplicate_of": "sample-002",
  "similar": [
    { "issue_id": "sample-002", "score": 0.83, "reason": "标题与报错栈高度重合" }
  ],
  "top_score": 0.83,
  "threshold": 0.75
}
```

- `verdict`：`duplicate`（`duplicate_of` 非空）或 `ok`。
- `duplicate_of` 只有在 `score >= threshold` 时才允许非空；临界区间（0.6~0.75）只进 `similar`，不判重复。

## 失败模式

1. 同一个报错的不同版本 → 判关联而不是重复；
2. 标题几乎一样但正文的复现条件不同 → 不判重复，进 `similar` 并写明差异；
3. 历史库为空 → 返回 `ok` + 空列表，不能抛异常；
4. 相似度算出来没有可解释理由 → 不给 `duplicate_of`。

## 权限边界

只读历史数据，不调用 GitHub 写接口。
