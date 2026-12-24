# 任务书 02 · 去重与关联 Agent（A3）

| 项 | 内容 |
| --- | --- |
| 学号 | F25011202 |
| 姓名 | 方帝斯 |
| 平台账号 | fangdisi070903-boop |
| 负责的 sub-agent | `a3_duplicate` 去重与关联 Agent |
| skill 名称 | `duplicate-linker` |
| 分支 | `feat/a3-duplicate-linker` |
| 评审人 | 宋佳威（组长） |
| 截止 | v1：12-28 23:59；联调修复：12-30 |

## 一、职责

在当前仓库历史 issue / PR 中检索与新 issue 相似的条目，判定是否重复，给出应关联的条目、相似度与理由。只建议，不关闭、不合并、不打标签。

## 二、为什么这个 agent 要单独拆

- **失败方式不同**：它错会把两个不同问题合并，导致真问题被埋在别人的 issue 里，比“答错一句”严重得多。
- **权限不同**：它需要读历史全量数据（几百上千条），其他 agent 只读当前这一条 issue。
- **验收标准不同**：别人看结论，它看“判定阈值与理由是否可复核”——每条重复结论都要能说清像在哪。

## 三、skill 规格：`duplicate-linker`

| 项 | 内容 |
| --- | --- |
| 描述 | 历史 issue/PR 相似检索（标题 + 正文 n-gram + 关键词交集），输出 top-k 相似与重复判定 |
| 输入 | `TriageRequest.title/body/labels` + `data/history/issues.json` |
| 输出 | `data = {duplicate_of, similar, top_score, threshold}` |
| 阈值 | ≥0.75 判重复；0.60~0.75 只进 `similar`；<0.60 丢弃 |
| 失败模式 | 同报错不同版本；标题一样但复现条件不同；历史库为空；无理由的重复判定 |

**实现要点**

- 相似度用可解释的组合分，不要只写一个魔法数：标题相似度 0.5 + 正文关键词交集 0.3 + 标签交集 0.2。
- 每条形如 `{"issue_id": "sample-002", "score": 0.83, "reason": "标题重合 3/4 词，报错栈一致"}`。
- 版本号不同要单独判断：`0.3.1` 与 `0.3.0` 视为同一问题族，但 `reason` 要写明版本差异。
- 历史库为空 / 文件缺失 → `verdict="ok"`、空列表、不抛异常。

## 四、交付物

| 路径 | 格式 | 要求 |
| --- | --- | --- |
| `src/agents/a3_duplicate/agent.py` | Python | 替换 v0 骨架，实现检索与判定 |
| `src/agents/a3_duplicate/SKILL.md` | Markdown | 已给初稿，补相似度公式与阈值标定过程 |
| `scripts/fetch_history.py` | Python | 抓取历史 issue 的脚本（标准库 urllib 即可），输出脱敏 JSON；不写 token |
| `data/history/issues.json` | JSON | ≥30 条历史条目（可脱敏伪数据），格式 `{issue_id,title,body,state}` |
| `tests/test_a3_duplicate.py` | unittest | ≥10 用例，覆盖第三节 4 条失败模式 + 阈值边界（0.74/0.75/0.76） |
| `docs/cases/02-去重误判复盘.md` | Markdown | ≥3 条误判：错并/漏并各至少 1 条 |

## 五、接口约定

- `duplicate_of` 只允许在 `score >= threshold` 时非空，且必须能在 `similar` 里找到对应条目。
- `similar` 最多 5 条，按分数降序；每条必须有 `reason`，无理由的条目直接丢掉。
- 只读历史数据与当前 issue；**禁止**调用 GitHub 写接口（关闭、合并、打标签）。
- 抓取脚本不得把 token 写进仓库，也不提交真实用户信息（作者名脱敏为 `user-1` 这类）。

## 六、验收标准

- [ ] `python3 run.py --only bug-002` 中 `duplicate_of` 指向历史同类条目（`hist-001` 方向），且 `reason` 可读。
- [ ] `python3 run.py --only feat-001` 不误判重复（历史库无同类需求）。
- [ ] 历史库置空时链路不崩，`verdict=ok`。
- [ ] `python3 -m unittest tests.test_a3_duplicate -v` 全绿，用例数 ≥10。
- [ ] `data/history/issues.json` 里无真实手机号、邮箱、内部链接。
- [ ] PR 只改自己目录、`scripts/fetch_history.py`、`data/history/`、自己的测试与复盘。

## 七、排期

| 时间 | 事项 |
| --- | --- |
| 12-26 | v0.1：历史库建好，相似度能算，先提 PR 对结构 |
| 12-28 | v1：阈值标定 + 10 条单测 + 抓取脚本说明 |
| 12-30 | 联调修复：按组长与 A5 反馈调阈值，补复盘 |

## 八、提交方式

分支 `feat/a3-duplicate-linker`，提交前缀 `a3:`，PR 里贴相似度分布（至少 5 条样本的 score）与单测输出。
