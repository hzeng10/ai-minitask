# Task 002 · 交互式 Shell 会话服务

> 本目录是 AI MiniTask 平台上的一道完整题目。考生从这里开始。

## 题目概述

实现一个**常驻服务**：监听 `ws://localhost:$APP_PORT`，每个连接开一个独立的交互式 shell 会话，按既定 JSON 协议双向转发输入/输出/窗口尺寸，并在 shell 退出后关闭连接。完整题面见 [`problem.md`](problem.md)。

评测时由题目自带的**评分客户端**连接你的服务、回放若干会话脚本、把每个会话录成 `.cast` 并打分。你只实现服务端。

## 评分一览

- **每个 case 6 级评分**（S/A/B/C/D/FAIL）；最终取两个 case 中最差档。
- **数值分映射**：S=100, A=90, B=80, C=70, D=60；FAIL 输出「本次考题不通过，请继续加强练习！加油！」。
- **不熟悉语言加分**：用平时不主写的语言通过测试 +20 分（`manifest.json` 中自声明 `unfamiliarLanguage: true`）。
- **理论最高分**：120。
- Case 1 考功能正确性（轻量会话），Case 2 考**大输出吞吐与不阻塞**。具体阈值见 [`problem.md`](problem.md) §5.2。

## 测试输入

本题的会话脚本（`sessions.json`）和评分阈值（`expected.json`）**已随仓库提供**，无需额外获取。

唯一需要你本地生成的是 Case 2 的大输入文件（约 32 MB，确定性生成，不入库）：

```bash
# Linux / macOS
bash inputs/case2/make-payload.sh
# Windows
inputs\case2\make-payload.cmd
```

**不要修改 `expected.json`**——它包含评分阈值与硬超时。

## 写你的 solution（5 步骤）

### Step 1：复制样例骨架

```bash
cp -r tasks/002-shell-session-service/sample-solution/ my-solution/      # Linux/macOS
Copy-Item -Recurse tasks\002-shell-session-service\sample-solution\ my-solution\   # Windows PowerShell
```

### Step 2：实现你的服务

监听 `ws://localhost:$APP_PORT`（端口从环境变量 `APP_PORT` 读），提供 `GET /health` 返回 `{"ok":true}`，按 [`problem.md`](problem.md) §4 的协议运行交互式 shell 会话。任何语言都行。

### Step 3：接上包装脚本

`sample-solution/run.sh` / `run.cmd` 已经替你处理好端口选择、就绪等待、调用评分客户端、收尾。**你通常只需把标着 `START YOUR SERVICE` 的那一行换成「启动你的服务」的命令。**

### Step 4（可选）：写依赖安装脚本

依赖装在 `setup.sh` / `setup.cmd`，并在 `manifest.json` 加 `"setup"` / `"setupWin"`。安装耗时不计入 `elapsedSeconds`。

### Step 5：本地跑 runner

```bash
bash tasks/002-shell-session-service/inputs/case2/make-payload.sh
RUNNER=python ./scripts/run-all.sh 002-shell-session-service ./my-solution
# 5 个 runner（python/go/java/cpp/rust）行为等价，挑顺手的即可
```

## 看评测结果

```
AI MiniTask · Python Runner v1.0.0
Task        : 002-shell-session-service
Final grade : S (worst grade across all cases)
Final score : 100
Report      : /path/to/report.json
```

`report.json` 含每个 case 的耗时、`.cast` 数量/格式校验、`output.json` 字段检查、错误归类。

## 常见问题

| 现象 | 原因 / 解决 |
|---|---|
| `error.category: MANIFEST_COUNTERS_MISMATCH` | 有会话没跑通（`succeeded < 会话数` 或 `failed > 0`）：该出现的输出没出现、`resize` 没生效、大输出卡死、或连接没在 shell 退出后关闭 |
| `error.category: PNG_COUNT_MISMATCH` | `.cast` 文件数 ≠ 会话数（多见于服务整个起不来，评分客户端连不上） |
| `error.category: SUBPROCESS_TIMEOUT` | 超过硬超时（case1=120s, case2=600s）；多半是大输出场景下服务**死锁**了 |
| `error.category: SUBPROCESS_SPAWN_FAILED` | `manifest.json` 的 `entrypoint` 路径不对，或脚本无执行权限（`chmod +x`） |
| grade=FAIL 但功能都过 | 性能未达任一档（耗时 ≥ FAIL 阈值），优化大输出路径 |
| case2 一直超时 | 把「从 shell 读」和「写回连接」解耦、持续排空，别在写阻塞时停读（见 problem.md §11） |

完整错误归类见根目录 [`../../docs/grading.md`](../../docs/grading.md)。

## 相关文件

- [`problem.md`](problem.md)：完整题面
- [`validator.json`](validator.json)：本题验证规则
- [`sample-solution/`](sample-solution/)：考生骨架（含可用的包装脚本模板）
- [`inputs/case1/`](inputs/case1/) · [`inputs/case2/`](inputs/case2/)：会话脚本与评分阈值
- 平台文档：[`../../README.md`](../../README.md) / [`../../spec.md`](../../spec.md) / [`../../design.md`](../../design.md)

## 考生交付件

提交方式与「交付件清单」（solution / reports / screenshots / ai-chat-history / time-tracking）与 001 一致，详见 [`../001-dxf-region-export/README.md`](../001-dxf-region-export/README.md) 的「考生交付件清单」一节；把其中与 PNG 相关的截图项替换为「`report.json` 最终成绩」与「一个 `.cast` 录制片段」即可。
