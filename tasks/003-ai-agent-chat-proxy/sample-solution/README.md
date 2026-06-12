# sample-solution — 考生骨架

这是给你看的**最小骨架**。它跑一个占位服务、**故意 FAIL**。把它替换成你的真实聊天代理服务即可。

## 文件

| 文件 | 作用 |
|---|---|
| `manifest.json` | `shell` 包装入口（`run.sh` / `run.cmd`） |
| `run.sh` / `run.cmd` | 完整可用的包装脚本模板（你通常只需改 `START YOUR SERVICE` 一行） |
| `server-stub.sh` / `server-stub.cmd` | 占位服务（**直接跑会 FAIL**，需你替换） |

## 三步开始

1. 复制本目录到你自己的工作目录：
   ```bash
   cp -r tasks/003-ai-agent-chat-proxy/sample-solution my-solution        # Linux/macOS
   ```
   ```powershell
   Copy-Item -Recurse tasks\003-ai-agent-chat-proxy\sample-solution my-solution   # Windows
   ```
2. 用任意语言实现你的服务，满足 [`../problem.md`](../problem.md) §4 的契约：
   - `GET /health` → `{"ok": true}`
   - `GET /api/aiAgent/providers` → 列出 `$MOCK_AGENT_DIR` 下发现的 provider
   - `POST /api/aiAgent/<provider>/chat` → 流式 SSE；spawn `$PYTHON $MOCK_AGENT_DIR/mock-<provider>.py …` 并按 §4 转译/透传
3. 把 `run.sh` / `run.cmd` 里 `START YOUR SERVICE` 那一行改成启动你的服务，然后本地评测：
   ```bash
   ./scripts/run-all.sh 003-ai-agent-chat-proxy ./my-solution
   ```

## 包装脚本要点（已在模板中处理好）

- 从注入的 `--conversations` 路径推导 task 根，定位 `driver/` 与 `agents/`；
- **选一个空闲端口**（切勿硬编码 3001——会和上一次遗留的服务撞端口导致卡死），`export APP_PORT`；
- `export MOCK_AGENT_DIR`（你的服务据此 spawn 上游）、`PYTHON`；
- 后台启动你的服务 → 等 `/health` → 调 `driver/driver.py` → **按端口杀掉你的服务**（释放 runner 的输出管道、避免遗留进程）。

> Windows 提示：模板用「按监听端口找 PID 再 `taskkill`」来收尾你的常驻服务——这比按窗口标题杀更可靠（`start /b` 进程没有窗口标题）。

## +20 不熟悉语言加分

若你借助 AI 工具用**平时不主写**的语言实现并通过（最终档位 ∈ {S,A,B,C,D}），在 `manifest.json` 把 `unfamiliarLanguage` 设为 `true`，额外 +20 分（基于诚信，runner 不验证）。

## 依赖

- 可自由引入任何**商业友好 license**（MIT/BSD/Apache/MPL-2.0/PSF/HPND）的三方依赖；不接受 GPL/AGPL。
- 安装步骤放 `setup.sh` / `setup.cmd`，安装耗时**不计入** `elapsedSeconds`。
