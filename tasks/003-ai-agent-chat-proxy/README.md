# 003 · AI Agent 聊天代理服务

> 来源：基于真实产品 OmniCADVision「应用内 AI Agent 聊天」功能（spec.md F16）改编。
> 完整题面见 [`problem.md`](problem.md)。

实现一层**聊天代理后端**：把不同上游 AI Agent（Claude Code 风格的 `stream-json` NDJSON / OpenClaw 风格的 OpenAI SSE）**统一流式转译**成同一种前端可解析的 SSE 帧，并转发 slash 命令、权限请求、错误信号；大输出（数十 MB）下边收边发、不阻塞不死锁。

## 快速开始

```bash
# 1) 复制骨架
cp -r tasks/003-ai-agent-chat-proxy/sample-solution my-solution        # Linux/macOS
Copy-Item -Recurse tasks\003-ai-agent-chat-proxy\sample-solution my-solution   # Windows

# 2) 实现你的服务（problem.md §4），把 run.sh/run.cmd 的 START YOUR SERVICE 一行改成启动它

# 3) 本地评测（任选 runner，5 套等价）
./scripts/run-all.sh 003-ai-agent-chat-proxy ./my-solution             # Linux/macOS
.\scripts\run-all.ps1 -Task 003-ai-agent-chat-proxy -Solution .\my-solution   # Windows PS
```

> 本题测试输入很小且**已在仓库中**（`inputs/case*/conversations.json`）；case2 的 32 MB 大流由上游 mock **现场生成**，**无需准备任何大文件**。

## 你要实现的契约（problem.md §4）

| 端点 | 作用 |
|---|---|
| `GET /health` | 探活，返回 `{"ok": true}` |
| `GET /api/aiAgent/providers` | 列出 `$MOCK_AGENT_DIR` 下发现的 provider |
| `POST /api/aiAgent/<provider>/chat` | 流式 SSE：spawn 上游 mock Agent，按统一帧格式转译/透传，以 `[DONE]` 收尾 |

统一 SSE 帧：`{"slash_commands":[…]}` / `{"choices":[{"delta":{"content":…}}]}` / `{"permission":{…}}` / `{"error":{…}}` / `[DONE]`。

## 目录

| 路径 | 内容 |
|---|---|
| [`problem.md`](problem.md) | 完整题面（背景 / 任务 / 协议 / 验收 / 评分） |
| [`validator.json`](validator.json) | 本题声明式验证规则（runner 读取） |
| [`agents/`](agents/) | 题目提供的上游 mock Agent（**你的服务 spawn 它们**，请勿修改） |
| [`driver/`](driver/) | 评分客户端（扮演前端，请勿修改） |
| [`inputs/case1`](inputs/case1) · [`case2`](inputs/case2) | 测试输入 + 评分阈值 |
| [`sample-solution/`](sample-solution/) | 考生骨架（占位服务，直接跑会 FAIL） |
| `reference-solutions/` | 出题方内部参考解（不展示，用于回测与标定） |

## 评分速览

- **功能**：任一会话不通过 → 该 case FAIL。
- **性能**：6 级档位（S/A/B/C/D/FAIL）按 wall-clock 耗时映射；最终档取两个 case 的最差档。
- **分数**：`{S:100,A:90,B:80,C:70,D:60}` + **不熟悉语言 +20**。
- case1 考功能全面性（发现 / 流式重组 / 透传 / slash / 多轮 / 权限 / 错误）；case2 考 32 MB 大流式吞吐不死锁。

详见 [`problem.md`](problem.md) §6，以及平台级 [`../../docs/grading.md`](../../docs/grading.md)。

## 交付件

- 你的 solution 目录（含 `manifest.json` 与启动脚本/程序）。
- 与 AI 编码工具的交互历史记录截图（平台鼓励 AI 辅助完成）。
