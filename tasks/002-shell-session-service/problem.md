# 002 · 交互式 Shell 会话服务

> 来源：基于真实产品中「网页远程交互式命令会话」的工程需求改编。

## 1. 题目背景

不少工具需要让一个前端页面通过网络连到本机、开一个**交互式命令会话**：用户在页面里敲命令，后端把输入送进本机的一个 shell，再把 shell 的输出实时回传给页面渲染。要把它做对，难点在于让远端的 shell 表现得**和你在本地直接敲命令时一模一样**——交互式 REPL、行编辑与历史、`Ctrl+C` 中断、窗口大小变化都要正确，并且在命令产生大量输出时也不能卡死。

本题要求你实现这条会话服务的**后端**。

## 2. 任务

实现一个**常驻服务程序**，满足：

1. 监听 `ws://localhost:$APP_PORT`（端口由环境变量 `APP_PORT` 给出，默认 `3001`）；
2. 提供 HTTP `GET /health`，返回 JSON `{"ok": true}`（供评测探活）；
3. **每个新连接 = 一个独立的交互式 shell 会话**：连接建立即启动一个 shell；
4. 按 §4 的协议在「连接」和「shell」之间双向转发输入、输出、窗口尺寸；
5. 会话内 shell 退出后，**关闭该连接**。

> 评测时，由一个**评分客户端**连接你的服务、回放若干会话脚本，并把每个会话录制下来打分。你**不需要、也不应**实现这个客户端——你只实现服务端（提交与衔接方式见 §7）。

## 3. 输入

### 3.1 运行环境

你的程序通过环境变量 `APP_PORT` 得到要监听的端口；没有其它命令行参数需要你解析（参数由 §7 的包装脚本处理）。

### 3.2 sessions.json（评分客户端读取，仅供你了解会被怎样驱动）

评分客户端会读取一个 `sessions.json`，按其中每个会话的脚本连接你的服务并回放。结构示意（你**不需要**解析它）：

```jsonc
{
  "sessions": [
    {
      "id": "arith",
      "cols": 80, "rows": 24,            // 会话初始窗口尺寸
      "steps": [
        { "type": "input",  "data": "echo $((21+21))\r" },   // 送入一行命令
        { "type": "expect", "pattern": "42" },               // 等这段输出出现
        { "type": "resize", "cols": 137, "rows": 42 },       // 调整窗口尺寸
        { "type": "expectExit" }                              // 等会话结束（连接关闭）
      ]
    }
  ]
}
```

## 4. 服务契约（协议）

客户端连到 `ws://localhost:$APP_PORT/` 后，双方以 **JSON 消息**（每条一个消息）通信。

**客户端 → 你的服务：**

| 消息 | 含义 |
|---|---|
| `{"type":"input","data":"<字符串>"}` | 把 `data` **原样**送入该会话 shell 的输入（含回车 `\r`、`Ctrl+C`（``）等控制字符） |
| `{"type":"resize","cols":<整数>,"rows":<整数>}` | 调整该会话的窗口尺寸 |

**你的服务 → 客户端：**

| 消息 | 含义 |
|---|---|
| `{"type":"output","data":"<字符串>"}` | 把 shell 产生的输出**原样**回传（含 ANSI 控制序列） |

**行为要求（评测据此判分，务必满足）：**

- **真实交互式会话**：输入必须送进一个**真实的、交互式的** shell，使其行为与你在本地直接敲命令一致——交互式 REPL、行编辑、`Ctrl+C` 中断、命令的退出码与副作用都要正常。
- **窗口尺寸生效**：收到 `resize` 后，shell 必须**感知到**新的窗口宽高（例如随后运行 `stty size`（类 Unix）/ `mode con`（Windows）能反映新尺寸）。
- **shell 选择**：类 Unix 用 `$SHELL`（缺省 `/bin/bash`）；Windows 用 `cmd.exe`。初始窗口 `cols=80, rows=24`。建议把会话环境的 `TERM` 设为一个标准的 256 色类型，以获得正常的交互式渲染。
- **大输出不阻塞**：当一次命令产生**大量输出**（数十 MB）时，必须持续、流式地把输出回传，不得因输出缓冲/背压而卡死或丢数据。
- **生命周期**：shell 进程退出后，必须关闭对应连接。

### 4.x 评分产物（由评分客户端写出，仅供你理解评测——你的服务不产生这些文件）

评分客户端会在 `--output-dir` 下创建**恰好一个**时间戳子目录，把每个会话录成一个 `.cast` 文件，并写一份 `output.json`（含 `totalSessions/succeeded/failed` 等计数器）。

## 5. 验收标准

### 5.1 功能验收（任一不通过 → 该 case FAIL）

| 检查项 | 要求 |
|---|---|
| 进程退出码 | 0 |
| 输出目录新增子目录 | 恰好 1 |
| 录制文件（`.cast`）数量 | 等于会话数 |
| 每个录制文件文件头 | 合法 |
| `output.json` 存在、合法 JSON、字段完整 | ✓ |
| `metadata.succeeded == 会话数 && metadata.failed == 0` | ✓ |

通过的关键，是你的服务对**每一个**会话都能正确建立、正确转发输入/输出/尺寸、正确收尾。任何一个会话脚本没跑通——该出现的输出没出现、`resize` 没生效、大输出卡死、shell 退出后连接没关——都会被记为该会话失败，从而 `failed > 0` 导致 FAIL。

### 5.2 性能分档（在功能验收通过的前提下）

**两个 case 独立打分，最终档位取最差档。**

**Case 1（3 个轻量会话）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 20 |
| A | < 40 |
| B | < 70 |
| C | < 100 |
| D | < 115 |
| FAIL | ≥ 115 |

**Case 2（单会话、约 32 MB 大输出）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 15 |
| A | < 30 |
| B | < 60 |
| C | < 120 |
| D | < 200 |
| FAIL | ≥ 200 |

**最终档位** = `worst(case1.grade, case2.grade)`。Case 2 主要考你的服务在大输出下的**吞吐与不阻塞**——朴素实现很容易在这里降档甚至卡死。

### 5.3 最终评分（字母档 → 数值分 + 不熟悉语言加分）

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

### 5.4 硬超时

- Case 1：120 秒
- Case 2：600 秒

超时立即 SIGKILL/TerminateProcess，该 case `grade=FAIL`。

## 6. 依赖与工具自由度

- **任意编程语言** 都可以提交。
- **可自由引入任何商业友好 license**（MIT/BSD/Apache/MPL-2.0/PSF/HPND）的三方依赖；**不接受** GPL/AGPL。
- **强烈鼓励使用 AI 编码工具**完成实现；额外鼓励用你不熟悉的语言冲 +20 分（见 §5.3）。
- 依赖安装放 `setup.sh`/`setup.cmd`，安装耗时**不计入** `elapsedSeconds`。
- Java 推荐 **JDK 21**。

## 7. 提交方式

你的程序是**常驻服务**，而 runner 以 `--sessions <path> --output-dir <path>` 调用一次性命令。用一个 shell 包装脚本把两者衔接起来：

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

1. 解析 runner 注入的 `--sessions` / `--output-dir`；
2. 选一个端口、`export APP_PORT`；
3. **后台启动你的服务**（模板里你通常只需替换 `START YOUR SERVICE` 那一行）；
4. 等待服务就绪；
5. 调用评测自带的评分客户端（位于 `<task>/driver/`，模板已从 `--sessions` 路径推导其位置）；
6. 透传退出码；结束时停掉你的服务。

字段说明见 [`../docs/manifest-format.md`](../../docs/manifest-format.md)。

## 8. 缓存规则

- 评测采用 **冷启动测量**：每次 runner 启动你的服务都视为首次运行。
- 禁止跨 case 共享状态以伪造性能。

## 9. 本地评测

**Linux / macOS：**

```bash
bash tasks/002-shell-session-service/inputs/case2/make-payload.sh   # 先生成 case2 大输入
./scripts/run-all.sh 002-shell-session-service ./my-solution
# 或指定 runner：
RUNNER=go ./scripts/run-all.sh 002-shell-session-service ./my-solution
```

**Windows PowerShell：**

```powershell
tasks\002-shell-session-service\inputs\case2\make-payload.cmd
.\scripts\run-all.ps1 -Task 002-shell-session-service -Solution .\my-solution
```

**Windows cmd：**

```cmd
tasks\002-shell-session-service\inputs\case2\make-payload.cmd
scripts\run-all.cmd 002-shell-session-service my-solution
```

评测完成后查看 `report.json` 里的 `summary.finalGrade`。

## 10. 样例

最小 sample-solution 见 [`sample-solution/`](sample-solution/)，包括：

- `manifest.json`：`shell` 包装入口
- `run.sh` / `run.cmd`：完整可用的包装脚本模板（你通常只需改一行）
- `server-stub.sh` / `server-stub.cmd`：占位服务（**直接跑会 FAIL**，需你替换为真实服务）
- `README.md`：如何切换语言、装依赖、本地调试，及 +20 加分说明

## 11. 提示

- 这道题 AI 编码工具能帮你完成大部分；真正考察的工程能力集中在两点：**让远端 shell 拥有真实交互式会话的行为**（行编辑、`resize` 生效、`Ctrl+C`），以及 **case 2 的大输出**。
- 大输出的难点是「边收边发」：如果你的服务在把输出写给连接时阻塞、却同时停止从 shell 读取，shell 的输出缓冲很快会被填满，双方互相等待就**死锁**了。要让读取与回传解耦、持续排空。
- 上面这些行为，用最朴素的「直接拿管道接子进程的标准输入输出」往往做不到（拿不到交互式行为、`resize` 也无从谈起）——需要更贴近真实会话的做法。具体用什么库或系统能力，留给你和你的 AI 工具去发现。

祝你拿到 S 档！
