# driver/ — 评分客户端（题目提供，请勿修改）

`driver.py` 扮演 OmniCADVision 的**浏览器聊天前端**（`src/aiAgent/.../chatClient.ts`）。包装脚本启动你的服务后，会以
`--conversations <conversations.json> --output-dir <dir> --port <port>` 调用它。它：

1. 读 `conversations.json`；
2. 对每个会话按 steps 与**你的服务**通信：
   - `GET /api/aiAgent/providers`（provider 发现断言）；
   - `POST /api/aiAgent/<provider>/chat`（流式读 SSE）；
3. 解析你发出的统一 SSE 帧（`slash_commands` / `choices.delta.content` / `permission` / `error` / `[DONE]`），并做断言；
4. 把每个会话收到的帧录成一份 `.transcript`（首行 `{"version": 1, …}` 作 magic）放进 `--output-dir` 下**恰好一个**时间戳子目录；
5. 写 `output.json`（`metadata.totalConversations/succeeded/failed` + 每会话条目）。

退出码 0 表示 driver 跑完并写出 output.json（每会话成败体现在计数器里，由 validator 校验）；非 0 仅表示 driver 自身用法/内部错误。

HTTP+SSE 客户端基于 Python 标准库 `http.client` 手搓，跨平台（含 Windows）。**SSE 帧分隔同时接受 `\n\n` 与 `\r\n\r\n`**（真实 OpenClaw 用 CRLF）。

> 为防止 driver 自身在大输出 case 成为瓶颈，`.transcript` 录制有上限（`RECORD_CAP`）；但断言用的是一段**滚动缓冲**——大输出的末尾哨兵仍须真正到达才算通过，所以你的服务必须把整条流转完，录制上限只影响落盘大小。
