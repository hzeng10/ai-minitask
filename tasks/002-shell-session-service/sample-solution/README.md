# Sample Solution 骨架

这是「002 · 交互式 Shell 会话服务」的最小考生骨架。**直接跑会 FAIL**（`server-stub` 是占位服务，什么都没实现）。

## 你要做的事

1. 实现你自己的服务：监听 `ws://localhost:$APP_PORT`，提供 `GET /health`，并按 [`../problem.md`](../problem.md) §4 的协议运行交互式 shell 会话；
2. 把 `run.sh` / `run.cmd` 里标着 `START YOUR SERVICE` 的那一行换成「启动你的服务」的命令（端口已通过环境变量 `APP_PORT` 传给你）；
3. 如需三方依赖，加 `setup.sh` 和/或 `setup.cmd`；
4. 复制整个目录到你自己的工作位置后再改，**别直接改这里**。

> `run.sh` / `run.cmd` 已经替你处理好：解析 `--sessions/--output-dir`、选端口并 export `APP_PORT`、等待服务就绪、调用评测自带的评分客户端、结束时停掉你的服务。**评分客户端在 `../driver/` 下，请勿修改或复制它**——它是评分用的，不是你要实现的部分。

## 1. 用什么语言/技术都行

服务可以用任何语言实现，只要能：监听本地端口、按 §4 收发 JSON 消息、把输入接到一个**真实交互式 shell** 并把输出流式回传。`run.sh` 用 `language: shell` 包装，所以无论你的服务是什么语言，提交方式都一样——只改 `START YOUR SERVICE` 那一行。

`manifest.json` 的 `language` 字段取值见 [`../../docs/manifest-format.md`](../../../../docs/manifest-format.md)；本题推荐保持 `shell` 包装。

## 2. 安装三方依赖

平台**允许任何商业友好 license 的依赖**（MIT/BSD/Apache/MPL-2.0/PSF/HPND；不接受 GPL/AGPL）。把安装步骤放进 `setup.sh`（Linux/macOS）/ `setup.cmd`（Windows），runner 在跑 case 前执行它，安装耗时**不计入** `elapsedSeconds`。在 `manifest.json` 里加：

```json
{
  "language": "shell",
  "entrypoint": "run.sh",
  "entrypointWin": "run.cmd",
  "setup": "setup.sh",
  "setupWin": "setup.cmd"
}
```

Java 推荐 **JDK 21**。

## 3. 鼓励使用 AI 编码工具

这道题考的是「工程结果」（功能正确 + 大输出场景下的吞吐与稳定），不是「是否手写」。**强烈鼓励** 使用 Claude Code / Copilot / Cursor / Cline 等工具完成实现。

### 进阶：用你不熟悉的语言换 +20 分

**如果你借助 AI 工具用一门自己平时不主写的语言完成实现并通过测试，可获得 +20 分**。在 `manifest.json` 里加：

```json
{
  "language": "shell",
  "entrypoint": "run.sh",
  "entrypointWin": "run.cmd",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python", "Java"]
}
```

- 诚信自声明，runner 不做技术验证
- FAIL 时不加分

## 4. 本地调试

把整个 sample-solution 复制出来、实现你的服务后，跑一次 runner（在 ai-minitask 仓库根目录）：

```bash
# Case 2 需要先生成大输入：
bash ../inputs/case2/make-payload.sh

./scripts/run-all.sh 002-shell-session-service ./path/to/my-solution
cat report.json
```

看 `report.json` 里 `summary.finalGrade`。想单独手测你的服务，可以自己起服务后直接调评分客户端：

```bash
APP_PORT=3001 <启动你的服务> &
python3 ../driver/driver.py --sessions ../inputs/case1/sessions.json \
                            --output-dir /tmp/my-test --port 3001
ls /tmp/my-test/*/      # 期望：N 个 .cast + output.json
```
