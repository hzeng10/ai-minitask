# AI MiniTask

**类 LeetCode 风格的 AI 编码训练系统**，题目取自真实业务场景（CAD 处理、AI 数据管道、性能优化等）。考生用 AI 编码工具（Claude Code / Copilot / Cursor / Cline 等）配合任意编程语言完成训练任务，平台标准化评测并给出档位 + 分数。

**4 大核心特征：**

- **AI 编码训练** — 题面是真实业务问题（非算法题），鼓励借助 AI 工具完成；考生侧不限语言、不限三方依赖（仅限商业友好 license）
- **多语言训练评测** — 5 套**完全等价**的 runner（Python / Go / Java / C++ / Rust），考生挑任意语言提交；用平时不熟悉的语言并通过测试可获 **+20 分**训练激励
- **动态加题** — 每道题是一个**自包含目录** `tasks/<id>/`（题面 + validator.json + 测试输入 + 考生骨架），新增题目**不需要改 runner**
- **真实指标评分** — 6 级档位（S/A/B/C/D/FAIL）按 wall-clock 耗时映射 + 13 类错误归类，不是单元测试通过数

平台架构与契约详见：
- [`spec.md`](spec.md) — 平台需求规格（What）
- [`design.md`](design.md) — 平台设计文档（How）
- [`docs/validator-spec.md`](docs/validator-spec.md) — 每题 `validator.json` 验证规则 schema

## 为什么 AI MiniTask

| 维度 | LeetCode 等算法平台 | 传统 take-home 题 | **AI MiniTask** |
|---|---|---|---|
| 题目类型 | 抽象算法 | 业务场景，但形式各异 | **真实业务场景 + 标准化契约** |
| 评测方式 | 自动判题（仅看正确性） | 招聘方手工评审 | **跨语言等价 runner + 6 级档位 + 错误归类** |
| 编程语言 | 平台选定的几种 | 任选 | **任选 + 不熟悉语言加分** |
| AI 工具 | 通常不允许 | 不规范 | **鼓励 + 题面要求 AI 交互记录截图** |
| 跨平台 | 平台代为运行 | 因人而异 | **5 runner × 3 OS 全部 byte-identical** |
| 可重复评测 | 黑盒 | 手动 | **本地可跑 + 报告 `report.json`** |

适合：希望练习"用 AI 编码工具完成完整工程任务"的工程师；招聘方做能力评估；团队内部技术训练。

## 题目列表

| ID | 标题 | 入口 | 来源 |
|---|---|---|---|
| 001 | DXF 区域导出 | [`tasks/001-dxf-region-export/`](tasks/001-dxf-region-export/README.md) | dxf2png |
| 002 | 交互式 Shell 会话服务 | [`tasks/002-shell-session-service/`](tasks/002-shell-session-service/README.md) | 网页远程终端 |
| 003 | AI Agent 聊天代理服务 | [`tasks/003-ai-agent-chat-proxy/`](tasks/003-ai-agent-chat-proxy/README.md) | OmniCADVision F16 |

> 每道题是一个**自包含目录**——题面、验证规则、测试输入、考生骨架、参考解都在 `tasks/<task-id>/` 下。本 README 是**平台**入口；选好题后请进入题目目录查看题目专用 README。
>
> **出题方动态新增题目**：复制 `tasks/001-dxf-region-export/` → 改名 `tasks/00N-<slug>/` → 替换 `problem.md` / `validator.json` / `inputs/` / `sample-solution/` 内容，**runner 完全不动**。详细 schema 见 [`docs/validator-spec.md`](docs/validator-spec.md)；契约定义见 [`spec.md`](spec.md) §2.2。

---

## 考生快速开始

**3 步开始训练：取数据 → 写 solution → 跑 runner。**

### 第 1 步：获取测试输入（**重要：测试数据不在本仓库中**）

为减小仓库体积，两个测试 DXF 文件及其对应的 `drawing.json` **不随仓库分发**。请按以下步骤自行准备：

1. 从出题方获取下列 4 个文件（联系方式见课程页面 / 招聘邮件）：
   - `case1/input.dxf`（约 16 MB）
   - `case1/drawing.json`
   - `case2/input.dxf`（约 83 MB）
   - `case2/drawing.json`

2. 把它们放到本仓库的固定路径下：

   ```
   tasks/001-dxf-region-export/inputs/
   ├── case1/
   │   ├── input.dxf       ← 你需要放进来
   │   ├── drawing.json    ← 你需要放进来
   │   ├── expected.json   ← 已在仓库中（评分阈值，不要改）
   │   └── README.md       ← 已在仓库中
   └── case2/
       ├── input.dxf       ← 你需要放进来
       ├── drawing.json    ← 你需要放进来
       ├── expected.json   ← 已在仓库中
       └── README.md       ← 已在仓库中
   ```

3. 检查命名严格匹配 `input.dxf` 和 `drawing.json`（runner 按这两个文件名查找）。

> **不要修改 `expected.json`** —— 它包含评分阈值、硬超时、期望 PNG 数等。修改后跑出来的分数无意义。

### 第 2 步：编写你的 solution

参考 [`tasks/001-dxf-region-export/sample-solution/`](tasks/001-dxf-region-export/sample-solution/) 骨架。题面详见 [`tasks/001-dxf-region-export/problem.md`](tasks/001-dxf-region-export/problem.md)。

> **推荐的 AI 编码训练流程：** 把 `problem.md` + `sample-solution/manifest.json` 喂给 Claude Code / Cursor，让 AI 工具生成初版后再调优 —— 这正是本平台想训练的工作方式。题目要求考生提交与 AI Agent 交互的历史记录截图作为交付件之一。

最小步骤：

```bash
# Linux / macOS
cp -r tasks/001-dxf-region-export/sample-solution/ my-solution/

# Windows PowerShell
Copy-Item -Recurse tasks\001-dxf-region-export\sample-solution\ my-solution\
```

然后：

1. 编辑 `my-solution/manifest.json`，把 `language` / `entrypoint` 指到你的程序（详见 [`docs/manifest-format.md`](docs/manifest-format.md)）。
2. 实现你的程序：接受 `--dxf <path> --drawing <path> --output-dir <path>` 三个参数，按 drawing.json 中 N 个 bbox 区域分别导出 2048×2048 PNG，并写一份 `output.json` 清单。
3. （可选）写 `setup.sh` / `setup.cmd` 安装三方依赖（耗时不计入评分）。

考生可自由引入任何商业友好 license（MIT/BSD/Apache/MPL-2.0/PSF/HPND）的依赖；**强烈鼓励使用 AI 编码工具**（Claude Code / Copilot / Cursor / Cline 等）。**用平时不熟悉的语言并通过测试可获 +20 训练激励分**，详见题面。

### 第 3 步：在本地用 runner 测试

任选一个 runner 跑测试。**5 个 runner 行为完全等价**（同一 solution 跑出的 `report.json` 在 mask 易变字段后 byte-identical），所以挑你最熟悉的工具链即可。

---

## 各 Runner 安装与运行指南

> 所有命令都假定在仓库根目录 `ai-minitask/` 下执行。

### A. Python Runner（最简单，零编译）

**前置：** Python 3.10+

**安装：**
- Linux：`sudo apt-get install python3` 或发行版自带
- macOS：`brew install python@3.12` 或自带
- Windows：`winget install Python.Python.3.12` 或访问 https://www.python.org/downloads/

**运行：**

```bash
# Linux / macOS
RUNNER=python ./scripts/run-all.sh 001-dxf-region-export ./my-solution

# Windows PowerShell
$env:RUNNER='python'
.\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution

# Windows cmd
set RUNNER=python
scripts\run-all.cmd 001-dxf-region-export my-solution
```

**直接调用（不走 dispatch 脚本）：**

```bash
python3 runners/python/runner.py --solution ./my-solution --task 001-dxf-region-export --report ./report.json
```

---

### B. Go Runner

**前置：** Go 1.21+

**安装：**
- Linux：`sudo snap install go --classic` 或访问 https://go.dev/dl/
- macOS：`brew install go`
- Windows：`winget install GoLang.Go`

**首次构建（runner 自带零三方依赖）：**

```bash
cd runners/go
go build -o runner ./...
cd ../..
```

Windows 上产物是 `runner.exe`：

```powershell
cd runners\go
go build -o runner.exe .\...
cd ..\..
```

> `scripts/run-all.sh` / `run-all.ps1` / `run-all.cmd` **会自动检测并按需构建**——首次运行时若 binary 不存在会自动 `go build`。无须手动构建。

**运行：**

```bash
# Linux / macOS
RUNNER=go ./scripts/run-all.sh 001-dxf-region-export ./my-solution

# Windows PowerShell
$env:RUNNER='go'
.\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution

# Windows cmd
set RUNNER=go
scripts\run-all.cmd 001-dxf-region-export my-solution
```

---

### C. Java Runner（JDK 21+）

**前置：** JDK 21 或更新版本

**安装：**
- Linux：`sudo apt-get install openjdk-21-jdk`
- macOS：`brew install openjdk@21`
- Windows：`winget install Microsoft.OpenJDK.21`

验证：`javac --version` 应输出 `javac 21.x.x` 或更高。

**首次构建：**

```bash
# Linux / macOS
cd runners/java
./build.sh
cd ../..
```

```powershell
# Windows PowerShell
cd runners\java
.\build.ps1
cd ..\..
```

```cmd
:: Windows cmd
cd runners\java
build.cmd
cd ..\..
```

构建产物：`runners/java/runner.jar`。同样地，dispatch 脚本会自动按需构建。

**运行：**

```bash
RUNNER=java ./scripts/run-all.sh 001-dxf-region-export ./my-solution        # Linux/macOS
$env:RUNNER='java'; .\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution  # Win PS
set RUNNER=java && scripts\run-all.cmd 001-dxf-region-export my-solution    # Win cmd
```

---

### D. C++ Runner（C++17）

**前置：** g++ 9+ / clang++ 9+（Linux/macOS）；MSVC 2019+ 或 MinGW（Windows）

**安装：**
- Linux：`sudo apt-get install build-essential`（自带 g++）
- macOS：`xcode-select --install`（自带 clang++）
- Windows MSVC：`winget install Microsoft.VisualStudio.2022.BuildTools`，从"x64 Native Tools Command Prompt for VS 2022"运行下面的构建脚本
- Windows MinGW：`winget install MSYS2.MSYS2` 然后在 MSYS2 中 `pacman -S mingw-w64-x86_64-gcc`

**首次构建：**

```bash
# Linux / macOS
cd runners/cpp
make
cd ../..
```

```powershell
# Windows PowerShell（自动检测 MSVC 或 MinGW）
cd runners\cpp
.\build.ps1
cd ..\..
```

```cmd
:: Windows cmd（同上，自动 fallback）
cd runners\cpp
build.cmd
cd ..\..
```

构建产物：`runners/cpp/runner`（Linux/macOS）或 `runners/cpp/runner.exe`（Windows）。

**运行：**

```bash
RUNNER=cpp ./scripts/run-all.sh 001-dxf-region-export ./my-solution         # Linux/macOS
$env:RUNNER='cpp'; .\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution  # Win PS
set RUNNER=cpp && scripts\run-all.cmd 001-dxf-region-export my-solution     # Win cmd
```

---

### E. Rust Runner

**前置：** Rust 1.70+（含 cargo）

**安装：**

```bash
# 跨平台（Linux / macOS / Windows WSL）
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
source ~/.cargo/env

# Windows（原生）
winget install Rustlang.Rustup
```

验证：`cargo --version` 应输出 `cargo 1.70+` 或更新。

**首次构建（编译可能需要 1-2 分钟）：**

```bash
# Linux / macOS
cd runners/rust
cargo build --release
cd ../..
```

```powershell
# Windows
cd runners\rust
cargo build --release
cd ..\..
```

构建产物：`runners/rust/target/release/runner`（Linux/macOS）或 `runners\rust\target\release\runner.exe`（Windows）。

**运行：**

```bash
RUNNER=rust ./scripts/run-all.sh 001-dxf-region-export ./my-solution        # Linux/macOS
$env:RUNNER='rust'; .\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution  # Win PS
set RUNNER=rust && scripts\run-all.cmd 001-dxf-region-export my-solution    # Win cmd
```

---

## 评测结果说明

每次评测产出一份 `report.json`（默认在仓库根目录），包含：

- `summary.finalGrade`：最终档位（S/A/B/C/D/FAIL）
- `summary.finalScore`：最终分数（S=100, A=90, B=80, C=70, D=60；不熟悉语言 +20）
- `summary.failMessage`：FAIL 时输出「本次考题不通过，请继续加强练习！加油！」
- 每个 case 的耗时、PNG 校验明细、output.json schema 检查、错误归类

跑完后控制台也会打印一句话总结：

```
AI MiniTask · Python Runner v1.0.0
Task        : 001-dxf-region-export
Solution    : /path/to/my-solution
Cases       : ['case1', 'case2']
Final grade : A (worst grade across all cases)
Final score : 90
Report      : /path/to/report.json
```

详细评分规则见 [`docs/grading.md`](docs/grading.md)。

---

## 常用 CLI 选项

`scripts/run-all.{sh,ps1,cmd}` 之外，所有 runner 都接受相同的 CLI 参数：

| 参数 | 说明 |
|---|---|
| `--solution PATH` | 必填。考生 solution 目录（含 manifest.json） |
| `--task ID` | 任务 ID，默认 `001-dxf-region-export` |
| `--case NAME` | 只跑某个 case（可重复，例如只跑 case1 调试） |
| `--cases DIR` | 自定义 case 根目录（默认 `tasks/<task>/inputs/`） |
| `--report PATH` | 报告输出路径，默认 `./report.json` |
| `--keep-output` | 保留考生产出 PNG / output.json（默认评测后删除） |
| `--verbose` / `-v` | 打印 spawn 命令、子进程 stderr tail |

例：只跑 case1 调试，保留考生输出：

```bash
RUNNER=python ./scripts/run-all.sh 001-dxf-region-export ./my-solution \
    --case case1 --keep-output --verbose
```

---

## 目录结构

```
ai-minitask/
├── README.md                                  # 本文件（平台入口）
├── spec.md                                    # 平台需求规格（What）
├── design.md                                  # 平台设计文档（How）
│
├── docs/                                      # 平台级开发者文档
│   ├── runner-design.md                       # 跨语言 runner 设计
│   ├── manifest-format.md                     # 考生 solution/manifest.json 格式
│   ├── grading.md                             # 评分细则
│   └── validator-spec.md                      # 每题 validator.json schema
│
├── runners/                                   # 5 套共享 runner（平台级）
│   ├── python/   (runner.py, Python 3.10+)
│   ├── go/       (Go 1.21+, std-only)
│   ├── java/     (JDK 21+, --release 21)
│   ├── cpp/      (C++17, MSVC / MinGW / g++)
│   └── rust/     (Rust 1.70+, std-only)
│
├── scripts/                                   # 评测脚本
│   ├── run-all.{sh,cmd,ps1}                   # 按 $RUNNER / %RUNNER% 派发
│   ├── run-with-runner.{sh,ps1}               # 显式指定 runner
│   └── clean-caches.{sh,cmd}                  # 清理评测残留缓存
│
└── tasks/                                     # 题目集（每题自包含）
    └── 001-dxf-region-export/
        ├── README.md                          # 题目专用快速开始
        ├── problem.md                         # 题面（中文）
        ├── validator.json                     # 本题验证规则
        ├── inputs/{case1,case2}/              # 测试样本（dxf+drawing 由考生自取）
        ├── sample-solution/                   # 考生骨架
        └── reference-solutions/dxf2png-wrapper/   # 出题方内部回测用
```

### 新增题目（task 002, 003...）的做法

平台已经把"加题"做成插件化流程，runner 完全不动：

1. 复制 `tasks/001-dxf-region-export/` 目录，改名为 `tasks/00N-<slug>/`（N 是题号；slug 用简短英文标识）
2. 重写 `problem.md`：简体中文描述背景、任务、输入输出、验收标准、性能分档
3. 重写 `validator.json`：声明本题的输入文件、输出格式、产出数量、清单 schema（schema 详见 [`docs/validator-spec.md`](docs/validator-spec.md)）
4. 替换 `inputs/case{1,2}/`：放入新的测试输入文件 + 修改 `expected.json` 的 `gradeThresholds` / `hardTimeoutSec` / `expectedPngCount`
5. 重写 `sample-solution/`：给考生看的最小骨架（`manifest.json` + 占位 entrypoint）
6. （推荐）写 `reference-solutions/`：出题方内部基准实现，用于跨 runner 等价性回测
7. （推荐）写本题专用 `README.md`：题目快速开始 + 交付件清单

完整契约定义见 [`spec.md`](spec.md) §2.2「出题方契约」。新增题目**不需要修改任何 runner 代码**——这是多题架构的核心承诺。

## Runner 等价性

5 个 runner 在相同输入下产出 **byte-identical** 的 `report.json`（mask 时间戳 / 绝对路径 / elapsedSeconds 后）。这是 "金标准" 约束，详见 [`docs/runner-design.md`](docs/runner-design.md)。

## 平台支持

| 环境 | Python | Go | Java | C++ | Rust |
|---|---|---|---|---|---|
| Ubuntu 22+ | ✅ python3 | ✅ go 1.21+ | ✅ OpenJDK 21 | ✅ g++ 11+ | ✅ rustc 1.70+ |
| macOS 13+ | ✅ python3 | ✅ go 1.21+ | ✅ OpenJDK 21 (brew) | ✅ clang++ | ✅ rustc 1.70+ |
| Windows 11 | ✅ python.org / store | ✅ go 1.21+ | ✅ OpenJDK 21 (winget) | ✅ MSVC / MinGW | ✅ rustc 1.70+ |

## 排错速查

| 现象 | 原因 / 解决 |
|---|---|
| `error: no cases under ...` | 没把 `input.dxf` 和 `drawing.json` 放到 `tasks/001-dxf-region-export/inputs/case{1,2}/`，按上面 "第 1 步" 操作 |
| `error.category: RUNNER_INTERNAL_ERROR, missing fixture` | 同上，case 目录里缺 `input.dxf` 或 `drawing.json` |
| `error.category: SUBPROCESS_SPAWN_FAILED` | manifest.json 的 `entrypoint` 路径不对，或目标 binary 没有执行权限（Linux/macOS 需 `chmod +x`） |
| `error.category: SUBPROCESS_TIMEOUT` | 你的程序超过 case 的硬超时（case1=250s, case2=1200s），需要优化算法 |
| `error.category: PNG_DIMENSION_MISMATCH` | 你产出的 PNG 不是 2048×2048，检查渲染设置 |
| `error.category: OUTPUT_DIR_MISSING` | 你的程序退出了但没在 `--output-dir` 下创建任何子目录 |
| `error.category: OUTPUT_DIR_TOO_MANY_SUBDIRS` | 你的程序在 `--output-dir` 下创建了 ≥2 个子目录（应该恰好 1 个） |
| `error.category: PNG_COUNT_MISMATCH` | PNG 数量与 `drawing.json` 中 `subSheetRange` 个数不符 |
| 报告 `grade=FAIL` 没有错误归类 | 看 `summary.finalGradeReason` 和 `cases[].error`；功能跑通但性能超时也会 FAIL |

详细错误归类对照表见 [`docs/grading.md`](docs/grading.md) §9。

## 许可证

平台代码：MIT。题目说明与测试 fixture 来源标注于各 `problem.md` 中。
