# solution/manifest.json 格式

考生提交的 solution 目录下必须有一份 `manifest.json`，runner 据此知道如何调用考生程序。

## 最小示例

```json
{
  "language": "python",
  "entrypoint": "main.py"
}
```

runner 会执行：

```
python3 <solution-dir>/main.py --dxf <case-dxf> --drawing <case-json> --output-dir <isolated-tmp>
```

## 完整字段

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `language` | string | 是 | 调用方式选择器，见下表 |
| `entrypoint` | string | 是 | 相对于 solution 目录的可执行 / 脚本 / class 路径 |
| `entrypointWin` | string | 否 | Windows 上的入口（若存在则优先于 `entrypoint`） |
| `setup` | string | 否 | Linux/macOS 上的安装脚本相对路径（如 `setup.sh`） |
| `setupWin` | string | 否 | Windows 上的安装脚本（如 `setup.cmd`） |
| `env` | object | 否 | 额外环境变量，会合并到子进程环境中 |
| `args` | array<string> | 否 | 追加到 CLI 末尾的额外参数（runner 已经给了 `--dxf/--drawing/--output-dir`，这里通常不需要） |
| `description` | string | 否 | 任意说明，runner 会原样回写到 `report.json` |
| `unfamiliarLanguage` | boolean | 否 | 自声明本次实现采用的是你 **平时不主写** 的语言。若 `true` 且测试通过，最终评分 +20。诚信自声明。 |
| `primaryLanguages` | array<string> | 否 | 列出你平时主写的语言（仅做记录，不影响评分） |
| `setupTimeoutSec` | number | 否 | `setup`/`setupWin` 脚本的硬超时秒数，默认 600。装大依赖（如 `cargo build` 含大量 crate）时可调高。 |

## `language` 枚举

| 值 | runner 实际执行的命令 |
|---|---|
| `python` / `python3` | `python3 <entrypoint>` |
| `node` | `node <entrypoint>` |
| `java-jar` | `java -jar <entrypoint>` |
| `java` | `java -cp <solution-dir>/build <entrypoint>` （entrypoint = 主类全名） |
| `go` | `<entrypoint>` （要求 entrypoint 是已编译的二进制） |
| `cpp` | `<entrypoint>` （已编译二进制） |
| `rust` | `<entrypoint>` （已编译二进制，等价于 `binary`） |
| `binary` | `<entrypoint>` （任意可执行；同 `cpp`/`go`/`rust`） |
| `shell` | `bash <entrypoint>` （Linux/macOS） 或 `cmd /c <entrypoint>` （Windows，配合 `entrypointWin`） |

## 安装三方依赖

考生 **可自由** 引入任何商业友好 license（MIT/BSD/Apache/MPL-2.0/PSF/HPND；**不接受** GPL/AGPL）的依赖。常见做法：

### Python

```json
{
  "language": "python",
  "entrypoint": "main.py",
  "setup": "setup.sh",
  "setupWin": "setup.cmd"
}
```

`setup.sh`：

```bash
#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`setup.cmd`（Windows）：

```cmd
@echo off
python -m venv .venv
call .venv\Scripts\activate.bat
pip install -r requirements.txt
```

### Java

```json
{
  "language": "java-jar",
  "entrypoint": "build/my-solver.jar",
  "setup": "build.sh",
  "setupWin": "build.cmd"
}
```

`build.sh`：

```bash
#!/usr/bin/env bash
mvn -B -q package
cp target/my-solver-*.jar build/my-solver.jar
```

### Go

```json
{
  "language": "go",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "setup": "build.sh",
  "setupWin": "build.cmd"
}
```

### C++ / 其他原生语言

```json
{
  "language": "binary",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "setup": "build.sh",
  "setupWin": "build.cmd"
}
```

### Rust solution 示例

```json
{
  "language": "rust",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "setup": "build.sh",
  "setupWin": "build.cmd",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python"],
  "description": "Rust solution, built via cargo build --release"
}
```

`build.sh`：

```bash
#!/usr/bin/env bash
set -e
cargo build --release
mkdir -p build
cp target/release/my-solver build/solver
```

`build.cmd`：

```cmd
@echo off
cargo build --release || exit /b 1
if not exist build mkdir build
copy /Y target\release\my-solver.exe build\solver.exe
```

## runner 调用流程

1. 读取 `manifest.json`
2. （若是 Windows 且 `setupWin` 存在）执行 `setupWin`；否则若 `setup` 存在则执行
3. 安装耗时 **不计入** `elapsedSeconds`（只在 `report.json` 单独的 `setupElapsedSeconds` 字段里记录）
4. 对每个 case 单独 spawn 子进程，注入 `--dxf/--drawing/--output-dir` 参数
5. 子进程进入 `--output-dir` 写时间戳子目录、N 张 PNG、`output.json`

## 鼓励使用 AI 编码工具 + 不熟悉的语言

本平台**显式鼓励**考生使用 Claude Code / Copilot / Cursor / Cline 等 AI 编码工具完成实现。考察点不在"是否手写"，而在工程结果：功能正确性 + 性能档位。

**进阶：用你不熟悉的语言**

为鼓励拓展技术广度，**如果你借助 AI 工具用一门自己平时不主写的语言完成实现并通过测试，可获得 +20 分** 奖励（见 [`grading.md`](grading.md) §4.1）。

声明方式：

```json
{
  "language": "rust",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python", "Java"]
}
```

例：日常写 Python/Java 的工程师，让 AI 帮自己用 Rust 完成实现并通过 S 档 → finalScore = 100 + 20 = **120 分**。

提示词参考：

> "我要实现一个 DXF 到 PNG 的转换工具。规格见 `tasks/001-dxf-region-export/problem.md`。我平时只写 Python，这次想用 Rust。请帮我用 Rust + dxf-rs（或类似 crate）实现一个接受 `--dxf/--drawing/--output-dir` 三个参数、按 drawing.json 的 subSheetRange 列表把 DXF 中对应区域分别导出为 2048×2048 PNG 的程序。"

## 平台无关性

`manifest.json` 字段一旦定下来，4 个 runner（Python/Java/C++/Go）的行为完全等价 —— 用任何一个跑出来的 `report.json` 在 mask 掉时间戳与绝对路径后应当 byte-identical。
