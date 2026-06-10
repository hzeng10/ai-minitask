# 参考实现（内部）— py-shell-service

> ⚠️ 内部用途：runner-equivalence 回归 + 性能阈值标定。**不对考生公开**，可使用准确术语。

纯标准库 Python 实现的交互式 shell 会话服务（Linux/macOS）：

- `server.py` — `pty.fork()` 起真实伪终端 shell；`GET /health` 探活；WebSocket 升级后按 `{input/resize/output}` 协议双向转发；shell 退出即关连接。
- `run.sh` / `run.cmd` — 包装脚本：选端口 → 后台起 `server.py` → 探活 → 调题目自带 `../../driver/driver.py`。
- `manifest.json` — `language: shell`，入口 `run.sh`。

Windows 不支持（`pty` 为 Unix-only）；Windows 参考需改用 ConPTY，暂不提供。

本地直接验证：

```bash
./scripts/run-all.sh 002-shell-session-service \
  tasks/002-shell-session-service/reference-solutions/py-shell-service
cat report.json
```
