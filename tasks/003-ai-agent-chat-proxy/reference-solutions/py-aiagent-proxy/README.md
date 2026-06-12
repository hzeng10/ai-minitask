# reference-solutions/py-aiagent-proxy（内部参考解，不展示给考生）

一个纯 Python 标准库的 AI Agent 聊天代理，对应 OmniCADVision 的 `server/aiAgent`。用于**跨 runner 等价性回测**与**性能阈值标定**，定义 S 档基线。

## 它做什么

- `GET /health` → `{"ok": true}`
- `GET /api/aiAgent/providers` → 扫描 `$MOCK_AGENT_DIR` 返回发现的 provider
- `POST /api/aiAgent/<provider>/chat` → `subprocess.Popen` spawn `$PYTHON mock-<provider>.py`，**逐行/逐块读上游 stdout、即时转译并 flush 给客户端**：
  - **claudecode**：解析 stream-json NDJSON → `slash_commands` / `choices.delta` / `permission` / `error` 帧，结尾 `[DONE]`；
  - **openclaw**：已是 OpenAI SSE → 原样透传。

关键工程点（题面提示的难点）：读上游与写客户端解耦、持续排空、`stderr=DEVNULL` 避免上游 stderr 管道塞满——这样 32 MB 大流不必整条缓冲、也不会背压死锁。

## 本地运行

```bash
./scripts/run-all.sh 003-ai-agent-chat-proxy ./tasks/003-ai-agent-chat-proxy/reference-solutions/py-aiagent-proxy
```

```powershell
.\scripts\run-all.ps1 -Task 003-ai-agent-chat-proxy -Solution .\tasks\003-ai-agent-chat-proxy\reference-solutions\py-aiagent-proxy
```

> 已在 Windows 上用 Python runner 实测：case1 = S、case2（32 MB）= S、occupied-port 自愈正常。其余 4 个 runner 的等价性回测在阈值标定时随评测环境一并跑。
