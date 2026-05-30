# Task 001 · DXF 区域导出

> 本目录是 AI MiniTask 平台上的一道完整题目。考生从这里开始。

## 题目概述

把 DXF CAD 文件按 `drawing.json` 中定义的 N 个 bbox 区域分别导出为 N 张 **2048×2048** 的 PNG，并产出一份 `output.json` 清单。完整题面见 [`problem.md`](problem.md)。

## 评分一览

- **每个 case 6 级评分**（S/A/B/C/D/FAIL）；最终成绩取两个 case 中最差档
- **数值分映射**：S=100, A=90, B=80, C=70, D=60；FAIL 输出「本次考题不通过，请继续加强练习！加油！」
- **不熟悉语言加分**：用平时不主写的语言通过测试 +20 分（在 `manifest.json` 中自声明 `unfamiliarLanguage: true`）
- **理论最高分**：120

具体阈值见 [`problem.md`](problem.md) §5.2。

## 测试输入（⚠️ 不在本仓库中）

为减小仓库体积，两个测试 DXF 文件和对应的 `drawing.json` **不随仓库分发**。你需要：

1. **从出题方获取 4 个文件**（联系方式见课程页面/招聘邮件）：
   - `case1/input.dxf`（约 16 MB）
   - `case1/drawing.json`
   - `case2/input.dxf`（约 83 MB）
   - `case2/drawing.json`

2. **放到本目录下的固定位置**：

   ```
   tasks/001-dxf-region-export/inputs/
   ├── case1/
   │   ├── input.dxf       ← 你需要放进来
   │   ├── drawing.json    ← 你需要放进来
   │   ├── expected.json   ← 已在仓库中（评分阈值，不要改）
   │   └── README.md       ← 说明
   └── case2/
       ├── input.dxf       ← 你需要放进来
       ├── drawing.json    ← 你需要放进来
       ├── expected.json   ← 已在仓库中
       └── README.md
   ```

3. 严格按 `input.dxf` / `drawing.json` 命名（runner 按这两个名字查找）。

4. **不要修改 `expected.json`**——它包含评分阈值、硬超时、期望 PNG 数等。改了跑出来的分没意义。

## 写你的 solution（5 步骤）

### Step 1：复制样例骨架

```bash
# Linux / macOS
cp -r tasks/001-dxf-region-export/sample-solution/ my-solution/

# Windows PowerShell
Copy-Item -Recurse tasks\001-dxf-region-export\sample-solution\ my-solution\
```

### Step 2：编辑 `my-solution/manifest.json`

声明你的实现语言和入口：

```json
{
  "language": "python",
  "entrypoint": "main.py",
  "unfamiliarLanguage": false
}
```

支持的 `language` 值见 [`../../docs/manifest-format.md`](../../docs/manifest-format.md)。

> **小贴士**：把 `unfamiliarLanguage` 设为 `true` 表示你借助 AI 工具用了平时不主写的语言（比如平时写 Python，这次用 Rust）。通过测试可获 +20 分。这是诚信自声明。

### Step 3：实现你的入口程序

接受三个 CLI 参数：

```
<your-program> --dxf <path> --drawing <path> --output-dir <path>
```

完成任务：

1. 读 DXF
2. 按 `drawing.json` 中 `drawing[].sheets[].subsheets[].subSheetRange` 列出的 N 个矩形区域
3. 每个区域导出 **2048×2048** PNG
4. 在 `--output-dir` 下新建**恰好一个**子目录（推荐 `<dxf-stem>-<yyyyMMdd-HH-mm-ss>`），把所有 PNG 和一份 `output.json` 清单放进去

具体输出格式见 [`problem.md`](problem.md) §4。

### Step 4（可选）：写依赖安装脚本

如果用 Python + ezdxf + resvg-py：

```bash
# my-solution/setup.sh
#!/usr/bin/env bash
python3 -m venv .venv
source .venv/bin/activate
pip install ezdxf resvg-py Pillow
```

```cmd
:: my-solution/setup.cmd
@echo off
python -m venv .venv
call .venv\Scripts\activate.bat
pip install ezdxf resvg-py Pillow
```

记得在 `manifest.json` 加 `"setup": "setup.sh"` 和 `"setupWin": "setup.cmd"`。

> 平台**强烈鼓励 AI 编码工具**（Claude Code / Copilot / Cursor 等）。可以让它帮你从 0 写完整 solution。参考提示词见 [`problem.md`](problem.md) §11。

### Step 5：在本地跑 runner 测试

任选一个 runner 跑：

```bash
# Linux / macOS（用 Python runner，最简单）
cd <仓库根目录>
RUNNER=python ./scripts/run-all.sh 001-dxf-region-export ./my-solution

# 或用 Go runner（最快，零启动开销）
RUNNER=go ./scripts/run-all.sh 001-dxf-region-export ./my-solution

# 调试单个 case
RUNNER=python ./scripts/run-all.sh 001-dxf-region-export ./my-solution \
    --case case1 --keep-output --verbose
```

```powershell
# Windows PowerShell
$env:RUNNER='python'
.\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution
```

5 个 runner 行为等价，挑你最方便的工具链即可。各 runner 安装与构建步骤见根目录 [`../../README.md`](../../README.md)。

## 看评测结果

跑完后控制台输出：

```
AI MiniTask · Python Runner v1.0.0
Task        : 001-dxf-region-export
Solution    : /path/to/my-solution
Cases       : ['case1', 'case2']
Final grade : A (worst grade across all cases)
Final score : 90
Report      : /path/to/report.json
```

详细信息在 `report.json`，包括：

- 每个 case 的耗时
- PNG 数量 / 尺寸校验明细
- output.json 字段检查
- 错误归类（如未通过）

## 常见问题

| 现象 | 原因 / 解决 |
|---|---|
| `error: no cases under ...` | 没把 `input.dxf` 和 `drawing.json` 放到 `inputs/case{1,2}/` |
| `error.category: SUBPROCESS_SPAWN_FAILED` | `manifest.json` 的 `entrypoint` 路径不对，或 binary 没执行权限（Linux/macOS 需 `chmod +x`） |
| `error.category: SUBPROCESS_TIMEOUT` | 你的程序超过硬超时（case1=250s, case2=1200s），需优化 |
| `error.category: PNG_DIMENSION_MISMATCH` | 产出 PNG 不是 2048×2048 |
| `error.category: OUTPUT_DIR_MISSING` | 你的程序退出了但没在 `--output-dir` 下创建任何子目录 |
| `error.category: OUTPUT_DIR_TOO_MANY_SUBDIRS` | 你创建了 ≥2 个子目录（应该恰好 1 个） |
| `error.category: PNG_COUNT_MISMATCH` | PNG 数 ≠ `drawing.json` 中 `subSheetRange` 个数 |
| grade=FAIL 但 case 都 pass | 性能未达任一档（耗时 ≥ FAIL 阈值），优化算法 |

完整错误归类对照见根目录 [`../../docs/grading.md`](../../docs/grading.md) §9。

## 进阶

- **想拿 S 档？** 性能基线来自 dxf2png 项目的 Gen-3 cold-cache 实测。优化思路（Recorder 复用 + rtree 桶分配 + 并行 SVG 栅格化）见 dxf2png 项目的 `spec.md`。
- **想拿 +20 加分？** 用你不熟悉的语言（让 AI 帮你写）。Rust 是一个不错的选择——内存安全 + 强类型 + 性能接近 C++。

---

## 考生交付件清单（提交评审时打包以下内容）

提交时请打包一个 `<your-name>-submission.zip`（或 `.tar.gz`），目录结构如下：

```
<your-name>-submission/
├── solution/                              # 你的完整 solution 目录（manifest.json + 源码 + setup 脚本）
│   ├── manifest.json
│   ├── main.py                            # 或对应你的入口
│   ├── setup.sh / setup.cmd               # 如有
│   └── ...                                # 你的全部源码与依赖说明
│
├── reports/                               # runner 评测产出
│   ├── report-case1.json                  # 跑 --case case1 的 report
│   ├── report-case2.json                  # 跑 --case case2 的 report
│   └── report-full.json                   # 跑两个 case 的 report（最终成绩）
│
├── screenshots/                           # 截图证据
│   ├── 01-build-success.png               # 你的代码 build 成功的终端截图（或考生程序自检 OK）
│   ├── 02-case1-run.png                   # runner 跑 case1 的终端输出截图
│   ├── 03-case2-run.png                   # runner 跑 case2 的终端输出截图
│   ├── 04-final-grade.png                 # runner 终端最终 "Final grade: X / Final score: NN" 一行特写
│   └── 05-sample-png-output.png           # 抽 1-2 张你产出的 2048×2048 PNG 给评审看（任选）
│
├── ai-chat-history/                       # 与 AI 编码工具的交互记录
│   ├── README.md                          # 简要说明：用了哪个 AI 工具、main prompt 是什么、迭代了多少轮
│   ├── claude-code-session.md             # 或 opencode-session.md / cursor-session.md
│   ├── prompts.md                         # 关键 prompt 摘录（即使用了 IDE 集成也尽量整理出来）
│   ├── time-tracking.md                   # ⭐ AI 解题总耗时（end-to-end）+ 分阶段耗时
│   └── screenshots/                       # ⭐ AI 耗时截图证据
│       ├── ai-session-start.png           # AI 会话开始时间戳的截图（含时间显示）
│       ├── ai-session-end.png             # AI 会话结束时间戳的截图（含时间显示）
│       └── ai-tool-usage-stats.png        # AI 工具用量统计（tokens / 消息数 / session 时长）
│
└── README.md                              # 一页交付说明（见下方模板）
```

### 各项明细

| 件名 | 内容 | 必填 |
|---|---|---|
| **solution/** | 完整可跑的 solution 目录。要求：`cp -r solution/ /tmp/test && cd <repo> && RUNNER=python ./scripts/run-all.sh 001-dxf-region-export /tmp/test` 能复现你的成绩 | ✓ |
| **reports/report-full.json** | 跑两个 case 的完整 report。报告里包含每 case 耗时、PNG 校验明细、最终档位与分数 | ✓ |
| **screenshots/04-final-grade.png** | runner 终端输出最末"Final grade : X / Final score : NN"那段的截图。必须能清楚看到你的 finalGrade 和 finalScore | ✓ |
| **screenshots/02-case1-run.png** + **03-case2-run.png** | 各跑一遍 case1 / case2 的终端完整输出截图（含报告写入路径） | ✓ |
| **ai-chat-history/** | 与 Claude Code / OpenCode / Cursor / Cline 等 AI 工具的核心交互。重点是你怎么把 problem.md 喂给 AI、怎么让它从骨架到 work 的关键往返。如果用了 `unfamiliarLanguage: true` 加分，这部分必看 | ✓ |
| **ai-chat-history/time-tracking.md** ⭐ | **AI 协助解题的总耗时记录**：从第一次打开 AI 工具到 runner 跑出 PASS 的 end-to-end 时长。分阶段细分：理解题面、设计方案、写代码、debug、性能调优。带具体时间戳 | ✓ |
| **ai-chat-history/screenshots/ai-session-start.png** ⭐ | AI 会话第一次提示的截图，必须能看到**当时的系统时间**（任务栏时钟 / 屏幕右上角时钟 / Claude Code session 时间戳） | ✓ |
| **ai-chat-history/screenshots/ai-session-end.png** ⭐ | AI 会话最后一次提示 / 你点 "complete" 时的截图，同样必须能看到**当时的系统时间** | ✓ |
| **ai-chat-history/screenshots/ai-tool-usage-stats.png** ⭐ | AI 工具自带的 session 统计页（Claude Code 的 `/status`、Cursor 的设置统计页等），含 tokens 用量 / 消息数 / 会话累计时长 | 推荐 |
| **screenshots/05-sample-png-output.png** | 你产出 PNG 的可视化抽样（用图片查看器打开后截屏，证明你确实渲染出了内容而非空白） | 推荐 |
| **screenshots/01-build-success.png** | 编译/打包/setup 步骤成功的截图（Rust `cargo build --release` / Java `javac` / Python `pip install` 等） | 推荐 |
| **README.md** | 一页纸交付说明：选用语言、关键依赖、性能瓶颈、AI 工具占多少比重、你的耗时（end-to-end）、踩过的坑 | ✓ |

### 推荐的交付说明 README 模板

```markdown
# <Your Name> · 001-dxf-region-export 交付

## 1. 我的实现

- **语言**：Rust 1.78（我平时主写 Python，本次借 AI 用 Rust 完成）
- **关键依赖**：`dxf-rs 0.6`, `resvg 0.41`, `image 0.25`
- **性能策略**：Recorder 复用 + Rayon 并行渲染 + …

## 2. 最终成绩

- case1：S（28.4s）
- case2：A（92.1s）
- finalGrade：**A**
- finalScore：**90 + 20（不熟悉语言加分）= 110**

## 3. AI 工具使用

- **工具**：Claude Code (Opus 4.7)
- **关键交互**：见 `ai-chat-history/claude-code-session.md`
- **AI 完成度**：约 70%（脚手架、ezdxf-rs 接入、并行渲染都由 AI 给出）
- **人工修改**：（描述你手动做的关键修复）
- **end-to-end 耗时**：约 3 小时 40 分（开始时间 2026-06-15 14:20，结束 18:00，具体阶段见 `ai-chat-history/time-tracking.md`，截图见 `ai-chat-history/screenshots/`）

## 4. 自评 / 遗留问题

- ...（坦诚说明）
```

### `ai-chat-history/time-tracking.md` 推荐模板

```markdown
# AI 协助解题耗时记录

## 1. End-to-End 总耗时

- **开始**：2026-06-15 14:20:08（截图见 `screenshots/ai-session-start.png`）
- **结束**：2026-06-15 18:00:43（截图见 `screenshots/ai-session-end.png`）
- **总时长**：3 小时 40 分钟 35 秒（end-to-end，含吃饭休息等中断时间）
- **纯 AI 交互时长**：约 2 小时 50 分钟（去除中断后的实际打字 + 等待 AI 响应 + 跑测试）

## 2. 分阶段耗时

| 阶段 | 起 | 止 | 时长 | AI 工具占比 |
|---|---|---|---|---|
| 0. 阅读 problem.md / spec.md / docs | 14:20 | 14:35 | 15 分 | 0% |
| 1. 把 problem 喂给 AI 并对齐方案 | 14:35 | 14:50 | 15 分 | 100% |
| 2. AI 生成脚手架（manifest.json / main.rs） | 14:50 | 15:10 | 20 分 | 95%（5% 手改 Cargo.toml） |
| 3. AI 接入 ezdxf-rs / resvg crate | 15:10 | 16:00 | 50 分 | 80%（中途两次手动 debug crate version 冲突） |
| 4. 跑 runner case1，第一次 PASS | 16:00 | 16:30 | 30 分 | 60%（看 PNG_DIMENSION_MISMATCH 报错后让 AI 修） |
| 5. 性能调优（从 C 档跑到 A 档） | 16:30 | 17:50 | 80 分 | 70%（Recorder + Rayon 都是 AI 提议） |
| 6. 整理交付件 | 17:50 | 18:00 | 10 分 | 0% |

## 3. AI 工具消耗

- Claude Code session：见 `screenshots/ai-tool-usage-stats.png`
- 消息往返数：~ 45 条
- Tokens 用量：~ 280K（约 30 万 tokens）

## 4. 自评

- AI 占比约 75%（脚手架 + 主体 + 性能优化路径都由 AI 给出，我手工修复细节）
- 最耗时的卡点：crate 版本兼容（耗 15 分）
- 如果再来一次：先让 AI 写 manifest.json 模板 + setup.sh，从一开始就锁版本
```

### 提交方式

按招聘邮件 / 课程公告的指引上传 zip。提交前用 `unzip -l <your>.zip` 自查一下，确保上述必填项齐全。

---

## 评审标准（出题方视角）

收到提交后，评审员会做这些事：

1. 解压你的 `solution/`，按 README 说明跑 `setup`
2. 跑 `RUNNER=<random>./scripts/run-all.sh 001-dxf-region-export <your-solution>` 复现你的成绩
3. 对比你提交的 `reports/` 和评审员复现的 report，若 finalGrade 一致则成绩有效
4. 抽查 `ai-chat-history/`，确认 AI 使用真实
5. **核对 `ai-chat-history/time-tracking.md` + 三张截图**（start / end / stats），确认 end-to-end 耗时与截图时间戳吻合；这是面试题评分中"AI 工具效率"维度的依据
6. （如 `unfamiliarLanguage: true`）抽查源码，确认确实是声明的语言写的

## 相关文件

- [`problem.md`](problem.md)：完整题面（中文）
- [`validator.json`](validator.json)：本题验证规则（runner 据此校验考生产出）
- [`sample-solution/`](sample-solution/)：考生骨架
- [`inputs/case1/expected.json`](inputs/case1/expected.json) / [`inputs/case2/expected.json`](inputs/case2/expected.json)：评分阈值
- 平台文档：[`../../README.md`](../../README.md) / [`../../spec.md`](../../spec.md) / [`../../design.md`](../../design.md)
