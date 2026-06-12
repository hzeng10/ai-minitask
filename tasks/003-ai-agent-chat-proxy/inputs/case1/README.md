# inputs/case1 — 功能正确性

7 个轻量会话，覆盖本题全部功能维度。`conversations.json` 由评分客户端读取并回放（你不需要解析它）。

| 会话 id | provider | 考点 |
|---|---|---|
| `discovery` | — | `GET /providers` 返回 claudecode + openclaw 均 installed |
| `stream-echo` | claudecode | 多个 text_delta 按序拼回完整回复 + `[DONE]` 收尾 |
| `echo-openclaw` | openclaw | OpenAI SSE 透传路径，客户端解析与 claudecode 一致 |
| `slash` | claudecode | 在任何 token 之前转发 `system.init` 的 `slash_commands`（含 `/code-review`） |
| `multiturn` | claudecode | 第二轮 `continue:true` 须透传给上游（`--continue` → `continued-turn`） |
| `permission` | claudecode | 上游工具拒绝 → `permission` 帧（`Bash(ls /)`） |
| `error` | claudecode | 上游 `is_error` → `error` 帧 |

- `expected.json`：评分阈值 + 硬超时（**不要修改**）。`expectedConversationCount=null` 表示 runner 从 `conversations.json` 自动推导会话数（=7）。
- 本 case 主要考功能正确性，耗时应轻松进 S；阈值宽松、为占位值，正式发布前需用参考服务在目标机实测标定。
