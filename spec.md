# AI MiniTask · 平台需求规格（spec.md）

> 本文档描述 AI MiniTask 平台**做什么**（What）。具体**怎么做**（How）见 [`design.md`](design.md)；具体某一道题的需求见 `tasks/<task-id>/problem.md`。

## 1. 平台目标与定位

AI MiniTask 是一个 **LeetCode 风格的工程编程题平台**，但聚焦真实业务场景（CAD 处理、AI 数据管道、性能优化等），而不是算法题。

**与 LeetCode 的关键差异：**
- 不限编程语言（5 套等价 runner：Python/Go/Java/C++/Rust）
- 不限三方依赖（考生可用任何商业友好 license 的库）
- **鼓励 AI 编码工具**（Claude Code / Copilot / Cursor / Cline），并**奖励使用不熟悉的语言**（+20 分）
- 评分基于 **真实可观测指标**（功能正确 + 实测耗时分档），不是单元测试通过数
- 题目用**简体中文**描述，便于中文工程师阅读

**典型用户：**
- **考生**：用 CLI 提交一个 solution 目录，里面包含 `manifest.json` 声明如何运行
- **出题方**：在 `tasks/<id>/` 下创建题目（题面 + 验证规则 + 测试输入 + 样例骨架）
- **评测方**：跑任一 runner 即可获得 byte-identical 的评分报告

## 2. 三方契约

平台靠 **三个互不耦合的契约**运转：

### 2.1 考生侧契约（Solution Contract）

考生提交一个目录，必须满足：

1. **`manifest.json`** 在目录根，声明启动方式：
   ```json
   {
     "language": "python|go|java|java-jar|node|cpp|rust|binary|shell",
     "entrypoint": "main.py",                 // 相对路径
     "entrypointWin": "build\\solver.exe",    // 可选，Windows 上优先
     "setup": "setup.sh",                     // 可选，runner 跑 case 前执行
     "setupWin": "setup.cmd",                 // 可选，Windows 对应
     "setupTimeoutSec": 600,                  // 可选，默认 600
     "env": {"FOO": "bar"},                   // 可选，附加环境变量
     "args": ["--extra"],                     // 可选，附加 CLI 参数
     "unfamiliarLanguage": true,              // 可选，自声明用不熟悉的语言（通过测试 +20）
     "primaryLanguages": ["Python"]           // 可选，仅作记录
   }
   ```
2. **CLI 参数约定**：runner 用以下参数调考生程序：
   ```
   <entrypoint> --dxf <path>           # 任务输入文件 1（参数名见 validator.json）
                --drawing <path>       # 任务输入文件 2
                --output-dir <path>    # 考生产出目录
   ```
   入参名取决于具体题目（在 `validator.json.inputs.files[].flag` 中声明）。
3. **输出约定**：考生程序必须：
   - 退出码 0
   - 在 `--output-dir` 下**恰好新建 1 个**子目录（命名格式不强制；推荐 `<stem>-<yyyyMMdd-HH-mm-ss>`）
   - 在该子目录里产出题目要求的产物 + 一份 `output.json` 清单

### 2.2 出题方契约（Task Contract）

每道题目录 `tasks/<task-id>/` 必须包含：

| 文件 | 必填 | 内容 |
|---|---|---|
| `problem.md` | ✓ | 简体中文题面：背景、任务、输入输出、验收标准、性能分档 |
| `validator.json` | ✓ | 验证规则（声明式）：输入文件、输出格式、产出数量、清单 schema |
| `inputs/case1/expected.json` | ✓ | 该 case 的评分阈值 + 硬超时 |
| `inputs/case1/input.dxf` | ✓ | 测试输入文件（命名按 validator.json） |
| `inputs/case1/drawing.json` | ✓ | 测试输入文件 |
| `inputs/case2/*` | ✓ | 第 2 个 case 同结构 |
| `sample-solution/` | ✓ | 给考生看的最小骨架（manifest.json + 占位 main） |
| `reference-solutions/` | 推荐 | 出题方内部基准实现（用于 runner 等价性回测） |
| `README.md` | 推荐 | 题目专用快速开始（如何取测试输入、如何提交） |

测试输入（`input.dxf` / `drawing.json`）若体量大（>1MB）可不入仓库，由考生从出题方获取。

### 2.3 评测方契约（Runner Contract）

平台提供 5 套 runner（Python/Go/Java/C++/Rust），它们**行为完全等价**：相同输入下产出 **byte-identical** 的 `report.json`（除时间戳、绝对路径、`elapsedSeconds` 等易变字段外）。

Runner 通用 CLI：

```
runner --solution <path>          # 必填：考生 solution 目录
       --task <id>                # 任务 ID，默认 001-dxf-region-export
       --cases <dir>              # 可选：覆盖默认 tasks/<id>/inputs
       --case <name>              # 可选：只跑某个 case（可重复）
       --report <path>            # 报告输出路径，默认 ./report.json
       --work-dir <dir>           # 可选：考生临时输出目录的根
       --keep-output              # 可选：保留考生产出
       --verbose / -v             # 可选：调试输出
```

## 3. 多平台、多语言支持矩阵

| 环境 | Python | Go | Java | C++ | Rust |
|---|---|---|---|---|---|
| Ubuntu 22+ | ✅ | ✅ | ✅ JDK 21+ | ✅ g++ 9+ | ✅ rustc 1.70+ |
| macOS 13+ | ✅ | ✅ | ✅ | ✅ clang++ | ✅ |
| Windows 11 | ✅ | ✅ | ✅ | ✅ MSVC / MinGW | ✅ |

考生侧 OS / 语言不限。出题方 + 评测方 fixture 必须在三平台都能跑（题面要明确"评测在 OS X 上跑"如有特殊约束）。

## 4. 评分体系

### 4.1 双层评分

每个 case 独立评：
- **功能性**：runner 按 validator.json 检查 13 类错误（见 §5），任一失败 → 该 case `grade=FAIL`
- **性能档**：在功能通过前提下按 wall-clock 耗时映射到 6 级（S/A/B/C/D/FAIL）；具体阈值在 `inputs/<case>/expected.json` 中

### 4.2 最终评分

```
if any case.functionalPass == false:
    finalGrade = "FAIL"
    finalScore = null
    output: "本次考题不通过，请继续加强练习！加油！"
else:
    finalGrade = worst(case.grade for each case)
    baseScore  = {S:100, A:90, B:80, C:70, D:60}[finalGrade]
    bonus      = 20 if manifest.unfamiliarLanguage else 0
    finalScore = baseScore + bonus
```

理论最高分：120（S 档 + 不熟悉语言 +20）。

## 5. 错误分类（13 类，全平台严格一致）

| 类别 | 触发条件 |
|---|---|
| `SUBPROCESS_TIMEOUT` | 子进程超过硬超时 |
| `SUBPROCESS_NONZERO_EXIT` | 子进程退出码 ≠ 0 |
| `SUBPROCESS_SPAWN_FAILED` | 子进程 spawn 失败（binary 不存在、权限不足等） |
| `OUTPUT_DIR_MISSING` | --output-dir 下未新建任何子目录 |
| `OUTPUT_DIR_TOO_MANY_SUBDIRS` | --output-dir 下新建子目录数 ≠ 1 |
| `OUTPUT_JSON_MISSING` | 时间戳子目录里缺 output.json |
| `OUTPUT_JSON_PARSE_ERROR` | output.json 不是合法 JSON |
| `OUTPUT_JSON_SCHEMA_VIOLATION` | output.json 字段缺失或类型错 |
| `PNG_COUNT_MISMATCH` | 产出文件数 ≠ 期望数 |
| `PNG_FILE_UNREADABLE` | 产出文件头不符（如非合法 PNG） |
| `PNG_DIMENSION_MISMATCH` | 产出文件尺寸 ≠ 期望 |
| `MANIFEST_COUNTERS_MISMATCH` | output.json 的 succeeded/failed 字段值不对 |
| `RUNNER_INTERNAL_ERROR` | runner 自身或 validator config 问题 |

> 错误码名前缀 `PNG_*` 是历史名（dxf2png 题）；未来非图像题可复用相同槽位（如 audio 题继续用 PNG_DIMENSION_MISMATCH 表示"音频时长不符"），或在 §5 文档中加新条目。

## 6. 依赖与许可证约束

### 考生侧

- **可自由引入** 任何商业友好 license（MIT/BSD/Apache/MPL-2.0/PSF/HPND）的依赖
- **不接受** GPL/AGPL/SSPL 等强 copyleft
- 安装步骤放在 `setup.sh` / `setup.cmd`（耗时不计入 `elapsedSeconds`）

### 平台侧（runner + 脚本）

- **零三方依赖**（5 个 runner 都仅用标准库）
- 这是为了让 runner 在任何评测环境一键运行，不需要先 `pip install` / `npm install` / `cargo fetch`

## 7. 不在范围内

平台**不做** 的事（明确划界，避免 scope creep）：

- 图像/音频**内容视觉/听觉比对**（只校验文件头 + 尺寸 + 数量）
- 单元测试通过率评分（考生自己跑测试，不上报给 runner）
- 代码风格 / lint 评分
- 安全审计（不扫描考生代码的恶意代码）
- 性能 profiling 详情（runner 只给 wall-clock 总耗时，不分阶段计时）
- 多 case 并发（runner 串行跑 case，便于 wall-clock 测量准确）

## 8. 演进版本

- **v1（当前）**：声明式 validator.json 支持简单题（产 N 个固定格式文件 + 一份清单）
- **v2（规划）**：subprocess validator fallback 支持复杂题（图像 hash 比对、业务规则推理）
- **v3（远期）**：多 case 并行评测、跨 case 缓存共享检测、容器化沙箱

具体设计见 [`design.md`](design.md) §8。
