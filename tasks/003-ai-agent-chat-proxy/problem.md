# 003 · AI Agent 聊天代理服务

> 来源：基于真实产品 OmniCADVision 中「应用内 AI Agent 聊天」功能（spec.md F16）的工程需求改编。

## 1. 题目背景

越来越多的桌面/网页应用把一个 **AI 编码 Agent** 直接嵌进产品里：用户在聊天面板里发消息，应用把它转给本机的某个 Agent 后端，再把 Agent 的**流式**回复实时渲染出来。难点不在聊天界面，而在中间那层**聊天代理（chat proxy）**：

- 后端可能是**好几种不同的 Agent**（如 Claude Code CLI、OpenClaw 网关……），它们的**输出格式各不相同**——有的吐 `stream-json` 风格的 NDJSON 事件流，有的吐 OpenAI 兼容的 SSE。代理要把它们**统一转译**成同一种前端可解析的流，让前端解析代码对所有 Agent 完全一致。
- 回复要**边产生边推送**（流式），不能等 Agent 全部说完再一次性返回；当一次回复很大（数十 MB）时也不能因缓冲/背压而卡死。
- 还要转发 Agent 的**附带信号**：可用的 slash 命令清单、需要用户授权的工具调用、上游错误。

本题要求你实现这层**聊天代理后端**。

## 2. 任务

实现一个**常驻服务程序**，满足：

1. 监听 `http://localhost:$APP_PORT`（端口由环境变量 `APP_PORT` 给出，默认 `3001`）；
2. 提供 HTTP `GET /health`，返回 JSON `{"ok": true}`（供评测探活）；
3. 提供 `GET /api/aiAgent/providers`，返回已发现的 Agent 列表；
4. 提供 `POST /api/aiAgent/<provider>/chat`，**流式**返回该 provider 的回复（SSE）；
5. 对每个 chat 请求，**spawn 题目提供的上游 mock Agent**（见 §5），读取其事件流并按 §4 **转译/透传**成统一 SSE 帧推给客户端。

> 评测时，由一个**评分客户端**（扮演前端浏览器）连接你的服务、回放若干「会话脚本」，并把每个会话录制下来打分。你**不需要、也不应**实现这个客户端或上游 mock Agent——它们都由题目提供（提交与衔接方式见 §7）。

## 3. 输入

### 3.1 运行环境

你的程序通过环境变量得到运行参数（均由 §7 的包装脚本注入，你不需要解析命令行）：

| 环境变量 | 含义 |
|---|---|
| `APP_PORT` | 你要监听的端口 |
| `MOCK_AGENT_DIR` | 题目提供的上游 mock Agent 所在目录（见 §5） |
| `PYTHON` | 运行 mock Agent 用的 Python 解释器（Linux/macOS 通常 `python3`，Windows `python`） |

### 3.2 conversations.json（评分客户端读取，仅供你了解会被怎样驱动）

评分客户端会读取一个 `conversations.json`，按其中每个会话的 steps 连接你的服务并回放。结构示意（你**不需要**解析它）：

```jsonc
{
  "conversations": [
    {
      "id": "stream-echo",
      "provider": "claudecode",
      "steps": [
        { "type": "providers", "expect": ["claudecode", "openclaw"] }, // GET /providers 断言
        { "type": "chat", "provider": "claudecode",
          "message": "@echo:hello", "expect": "hello" },               // POST /chat 断言拼回的回复
        { "type": "chat", "provider": "claudecode",
          "message": "@turn", "continue": true, "expect": "continued-turn" }
      ]
    }
  ]
}
```

## 4. 服务契约（协议）

你的服务必须提供以下 3 个端点。

### 4.1 `GET /health`
返回 `200`，body `{"ok": true}`。

### 4.2 `GET /api/aiAgent/providers`
返回 `200`，列出你发现的 provider（即 `MOCK_AGENT_DIR` 下存在对应 mock 文件的 provider）：

```json
{"providers":[{"name":"claudecode","installed":true},{"name":"openclaw","installed":true}]}
```

### 4.3 `POST /api/aiAgent/<provider>/chat`
请求体 JSON：`{"message":"<用户文本>","continue":<bool>}`。
响应 `Content-Type: text/event-stream`，**流式**发送如下 SSE 帧（每帧 `data: <payload>`，帧间空行分隔）：

| 帧 | 含义 / 时机 |
|---|---|
| `data: {"slash_commands":[…]}` | 可选首帧：把上游公布的 slash 命令清单转发（须在任何 token 之前） |
| `data: {"choices":[{"delta":{"content":"<片段>"}}]}` | 0+ 个 token 增量（OpenAI 风格 delta） |
| `data: {"permission":{"tool":"Bash","pattern":"Bash(ls /)"}}` | 上游拒绝某工具、需要用户授权时 |
| `data: {"error":{"message":"…"}}` | 上游报错时 |
| `data: [DONE]` | 终止帧（每次 chat 必须以它收尾） |

**行为要求（评测据此判分，务必满足）：**

- **统一转译**：不同上游格式（见 §5）必须被你转译成**上面这一种**帧格式，使评分客户端对所有 provider 用同一套解析逻辑。claudecode 的 NDJSON 事件须翻译，openclaw 的 OpenAI SSE 可基本透传。
- **流式不阻塞**：必须**边读上游边写客户端**、持续排空；当一次回复产生**大量数据**（数十 MB）时，不得因缓冲/背压而卡死或丢数据。
- **多轮上下文**：当请求 `continue:true` 时，你必须把「延续上一轮」的标志透传给上游（claudecode 对应 `--continue`，即真实世界的 `claude -p -c`）。
- **Slash 命令发现**：claudecode 上游会在 `system.init` 事件里带 `slash_commands`，你须在任何 token 之前把它转成 `slash_commands` 帧。
- **权限 / 错误**：上游的「工具拒绝」事件→`permission` 帧；上游的 `is_error` 结果→`error` 帧；正常结束→`[DONE]`。

### 4.x 评分产物（由评分客户端写出，仅供你理解评测——你的服务不产生这些文件）

评分客户端会在 `--output-dir` 下创建**恰好一个**时间戳子目录，把每个会话录成一个 `.transcript` 文件，并写一份 `output.json`（含 `totalConversations/succeeded/failed` 等计数器）。

## 5. 上游 mock Agent（题目提供，请勿修改）

`MOCK_AGENT_DIR` 下有两个 mock Agent，**站位**真实世界的 `claude` / `openclaw` CLI。你的服务**spawn** 它们、读取其 stdout、按 §4 转译。调用约定：

```
$PYTHON $MOCK_AGENT_DIR/mock-claudecode.py --message "<用户文本>" [--continue]
$PYTHON $MOCK_AGENT_DIR/mock-openclaw.py   --message "<用户文本>" [--continue]
```

**`mock-claudecode.py` 输出 NDJSON（每行一个 JSON，stream-json 风格）：**
```jsonc
{"type":"system","subtype":"init","slash_commands":["/clear","/help","/model","/code-review",...]}
{"type":"stream_event","event":{"type":"content_block_delta","delta":{"type":"text_delta","text":"<片段>"}}}
{"type":"system","subtype":"permission_denied","tool":"Bash","pattern":"Bash(ls /)"}
{"type":"result","subtype":"success","is_error":false}      // 或 {"type":"result","is_error":true,"error":"<msg>"}
```
→ 你须过滤出 `content_block_delta`→`text_delta` 转成 delta 帧；把 init 的 `slash_commands`、permission_denied、is_error 分别转成对应帧；结尾补 `[DONE]`。

**`mock-openclaw.py` 输出 OpenAI 兼容 SSE：** `data: {"choices":[{"delta":{"content":"h"}}]}` … `data: [DONE]`（帧间空行分隔，可能用 `\r\n`）。
→ 基本**透传**即可（评分客户端两种换行都接受）。

mock 的具体回复由 `--message` 的**指令前缀**决定（确定性，便于评测）：`@echo:<文本>` 回送文本、`@slash` 公布 slash 命令、`@turn` 区分首轮/续轮、`@permission` 触发授权、`@error` 触发错误、`@big:<MB>` 流式吐约 `<MB>` MB 文本（末尾才出现哨兵）。你**不需要**关心这些语义，只需忠实转译上游输出。

## 6. 验收标准

### 6.1 功能验收（任一不通过 → 该 case FAIL）

| 检查项 | 要求 |
|---|---|
| 进程退出码 | 0 |
| 输出目录新增子目录 | 恰好 1 |
| 录制文件（`.transcript`）数量 | 等于会话数 |
| 每个录制文件文件头 | 合法 |
| `output.json` 存在、合法 JSON、字段完整 | ✓ |
| `metadata.succeeded == 会话数 && metadata.failed == 0` | ✓ |

通过的关键，是你的服务对**每一个**会话都能正确发现 provider、正确转译/透传流、正确转发 slash/权限/错误信号、正确以 `[DONE]` 收尾。任何一个会话脚本没跑通——该出现的回复没拼对、`slash_commands` 没转发、`continue` 没透传、权限/错误帧没出、大输出卡死、流没以 `[DONE]` 收尾——都会被记为该会话失败，从而 `failed > 0` 导致 FAIL。

### 6.2 性能分档（在功能验收通过的前提下）

**两个 case 独立打分，最终档位取最差档。**

**Case 1（7 个轻量会话：发现 / 流式重组 / openclaw 透传 / slash / 多轮 / 权限 / 错误）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 20 |
| A | < 40 |
| B | < 70 |
| C | < 100 |
| D | < 115 |
| FAIL | ≥ 115 |

**Case 2（单会话、约 32 MB 大流式回复）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 15 |
| A | < 30 |
| B | < 60 |
| C | < 120 |
| D | < 200 |
| FAIL | ≥ 200 |

**最终档位** = `worst(case1.grade, case2.grade)`。Case 2 主要考你的服务在大输出下的**吞吐与不阻塞**——朴素实现（先把上游读完再回、或写客户端阻塞时停读上游）很容易在这里降档甚至卡死。

### 6.3 最终评分（字母档 → 数值分 + 不熟悉语言加分）

| 字母档 | 分数 |
|---|---|
| S | 100 |
| A | 90 |
| B | 80 |
| C | 70 |
| D | 60 |
| FAIL | 不出分 |

**不熟悉语言加分（+20）：** 若你借助 AI 工具用**平时不主写**的语言完成实现并通过（最终档位 ∈ {S,A,B,C,D}），额外 +20 分。在 `manifest.json` 自声明 `unfamiliarLanguage: true`（基于诚信，runner 不验证）。

```
if functionalPass == false or finalGrade == "FAIL":
    finalScore = (无)；输出: "本次考题不通过，请继续加强练习！加油！"
else:
    finalScore = {S:100,A:90,B:80,C:70,D:60}[finalGrade] + (20 if unfamiliarLanguage else 0)
```

| 场景 | 最终档 | unfamiliarLanguage | 分数 |
|---|---|---|---|
| 熟悉语言，case1=S case2=A | A | false | 90 |
| 熟悉语言，两 case 都 S | S | false | 100 |
| 不熟悉语言，case1=A case2=B | B | true | 80 + 20 = **100** |
| 任一 case 功能失败 | FAIL | 任意 | 不通过消息 |

### 6.4 硬超时

- Case 1：120 秒
- Case 2：600 秒

超时立即 SIGKILL/TerminateProcess，该 case `grade=FAIL`。

## 7. 提交方式

你的程序是**常驻服务**，而 runner 以 `--conversations <path> --output-dir <path>` 调用一次性命令。用一个 shell 包装脚本把两者衔接起来：

```json
{
  "language": "shell",
  "entrypoint": "run.sh",
  "entrypointWin": "run.cmd",
  "unfamiliarLanguage": false,
  "primaryLanguages": ["Python"]
}
```

`run.sh` / `run.cmd` 的职责（[`sample-solution/`](sample-solution/) 已提供完整可用模板）：

1. 解析 runner 注入的 `--conversations` / `--output-dir`；
2. 由 `--conversations` 路径推导 task 根，定位 `driver/driver.py` 与 `agents/`；
3. 选一个端口、`export APP_PORT`；`export MOCK_AGENT_DIR=<task>/agents`、`export PYTHON=…`；
4. **后台启动你的服务**（模板里你通常只需替换 `START YOUR SERVICE` 那一行）；
5. 等待服务 `GET /health` 就绪；
6. 调用评测自带的评分客户端（位于 `<task>/driver/`，模板已从 `--conversations` 路径推导其位置）；
7. 透传退出码；结束时停掉你的服务。

字段说明见 [`../docs/manifest-format.md`](../../docs/manifest-format.md)。

## 8. 缓存规则

- 评测采用 **冷启动测量**：每次 runner 启动你的服务都视为首次运行。
- 禁止跨 case 共享状态以伪造性能。

## 9. 本地评测

**Linux / macOS：**

```bash
./scripts/run-all.sh 003-ai-agent-chat-proxy ./my-solution
# 或指定 runner：
RUNNER=go ./scripts/run-all.sh 003-ai-agent-chat-proxy ./my-solution
```

**Windows PowerShell：**

```powershell
.\scripts\run-all.ps1 -Task 003-ai-agent-chat-proxy -Solution .\my-solution
```

**Windows cmd：**

```cmd
scripts\run-all.cmd 003-ai-agent-chat-proxy my-solution
```

> 本题测试输入很小（`conversations.json` 已在仓库中），case2 的 32 MB 大流由上游 mock 现场生成，**无需准备任何大文件**。评测完成后查看 `report.json` 里的 `summary.finalGrade`。

## 10. 样例

最小 sample-solution 见 [`sample-solution/`](sample-solution/)，包括：

- `manifest.json`：`shell` 包装入口
- `run.sh` / `run.cmd`：完整可用的包装脚本模板（你通常只需改一行）
- `server-stub.sh` / `server-stub.cmd`：占位服务（**直接跑会 FAIL**，需你替换为真实服务）
- `README.md`：如何切换语言、装依赖、本地调试，及 +20 加分说明

## 11. 提示

- 这道题 AI 编码工具能帮你完成大部分；真正考察的工程能力集中在两点：**把不同上游格式统一转译成同一种流式帧**（claudecode 的 stream-json 要翻译、openclaw 的 SSE 要透传、slash/权限/错误都要转发），以及 **case 2 的大流式吞吐**。
- 大输出的难点是「边收边发」：如果你的服务在把帧写给客户端时阻塞、却同时停止从上游读取，上游的输出缓冲很快会被填满，双方互相等待就**死锁**了。要让「读上游」与「写客户端」解耦、持续排空（注意别让上游的 stderr 管道塞满）。
- 上游是你 spawn 的子进程，逐行读它的 stdout 并即时 flush 给客户端，通常就能拿到流式行为。具体用什么 HTTP 框架或 SSE 写法，留给你和你的 AI 工具去发现。

祝你拿到 S 档！
