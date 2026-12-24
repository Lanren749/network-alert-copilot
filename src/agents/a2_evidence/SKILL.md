# skill: repro-evidence-check

- **agent**：`a2_evidence` 证据核查 Agent
- **负责人**：刘俊良（F25011528 / liulian1666）
- **任务书**：`docs/tasks/01-liujunliang-a2-evidence.md`

## 描述

检查一条 bug/question 类 issue 是否带够复现证据，输出缺件清单与可复现性评分，决定是“继续分诊”还是“先追问提交者”。

判断只看四类证据，不看语气、不看作者身份：

| 证据类别 | 判定标准（示例） | 缺失时的后果 |
| --- | --- | --- |
| 复现步骤 | 有序步骤 ≥ 3 步，且含触发动作 | 无法复现，追问 |
| 版本信息 | 项目版本号或 commit sha | 无法定位引入点，追问 |
| 运行环境 | 操作系统 / 运行时版本 / 依赖版本 | 无法排除环境因素，追问 |
| 现象证据 | 完整报错栈、日志片段或截图描述 | 无法确认现象，追问 |

## 输入

`TriageRequest`（见 `src/contracts.py`），可用字段：`title`、`body`、`labels`、`upstream["a1_router"]`。

## 输出

`AgentResult`，其中 `data` 固定为：

```json
{
  "missing_info": ["缺版本信息", "无完整报错栈"],
  "reproducibility": 0.5,
  "ask_list": ["请在 issue 里补充 python -V 的输出"],
  "blocking": true
}
```

- `verdict`：`ok`（证据够，继续）或 `needs_more_info`（缺件，编排层会跳过去重直接进追问）。
- `verdict=needs_more_info` 时 `ask_list` 不能为空，`blocking` 必须为 `true`。
- `confidence`：对本次判定本身的把握，证据残缺时不要写 0.99。

## 失败模式（必须覆盖到单测里）

1. 正文很长但全是抱怨 → 不能因为“字数多”判为证据齐；
2. 贴了截图链接但打不开 → 记为缺失，不算现象证据；
3. 老 issue 里引用了别的 issue 的报错栈 → 不算本条的独立证据；
4. 空正文 → `needs_more_info` + `blocking=true`，不能抛异常。
