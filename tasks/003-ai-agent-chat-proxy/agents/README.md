# agents/ — 上游 mock Agent（题目提供，请勿修改）

这两个程序**站位**真实世界的 `claude` / `openclaw` CLI。**你的聊天代理服务 spawn 它们**，读取其 stdout，按 [`../problem.md`](../problem.md) §4 转译/透传成统一 SSE 帧。评分客户端（`../driver/`）**不会**直接 spawn 它们——只有你的服务会（这正是“代理”的职责）。

| 文件 | 角色 | 输出格式 |
|---|---|---|
| `mock-claudecode.py` | 站位 `claude -p --output-format stream-json` | NDJSON（stream-json 事件，每行一个 JSON） |
| `mock-openclaw.py` | 站位 OpenClaw 网关 | OpenAI 兼容 SSE（`data: {…}` 帧，空行分隔） |

## 调用约定

```
$PYTHON mock-claudecode.py --message "<用户文本>" [--continue]
$PYTHON mock-openclaw.py   --message "<用户文本>" [--continue]
```

`$PYTHON` 与所在目录由包装脚本通过 `PYTHON` / `MOCK_AGENT_DIR` 环境变量提供。

## 指令表（`--message` → 行为，确定性）

| message | claudecode | openclaw |
|---|---|---|
| `@echo:<文本>` | 把 `<文本>` 拆成多个 text_delta 流回 | 同左（OpenAI delta） |
| `@slash` | 先发 `system.init`（含 `/code-review` 等），再流回一句短回复 | （仅 echo/big） |
| `@turn` | 缺省 → `first-turn`；带 `--continue` → `continued-turn` | 同左 |
| `@permission` | 发 `permission_denied`（`Bash(ls /)`）后正常结束 | — |
| `@error` | 发 `result.is_error=true` | — |
| `@big:<MB>` | 流回约 `<MB>` MB digit-free 文本，末尾哨兵 `SENTINEL-1337` | 同左 |

> 输出均为纯 Python 标准库、跨平台，并显式以 `\n` 行尾（关闭 Windows CRLF 转换）以保证字节确定性。真实 OpenClaw 会用 `\r\n`——评分客户端两种换行都接受，你的透传不必纠结换行。
