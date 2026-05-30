# Sample Solution 骨架

这是「001 · DXF 区域导出」的最小考生骨架。**直接跑会 FAIL**（`main.py` 是占位实现）。你需要：

1. 把 `main.py` 替换成你的真实实现（或者改 `manifest.json` 用其它语言）；
2. 如需三方依赖，加 `setup.sh` 和/或 `setup.cmd`；
3. 复制整个目录到你自己的工作位置后再修改，**别直接改这里**。

## 1. 切换语言

`manifest.json` 中 `language` 字段的取值（详见 [`../../docs/manifest-format.md`](../../../../docs/manifest-format.md)）：

| 值 | 实际命令 | 何时用 |
|---|---|---|
| `python` / `python3` | `python3 <entrypoint>` | Python 脚本 |
| `node` | `node <entrypoint>` | Node.js |
| `java-jar` | `java -jar <entrypoint>` | 打包好的 jar |
| `java` | `java -cp build <entrypoint>` | 主类全名（需先构建到 `build/`） |
| `go` / `cpp` / `binary` | `<entrypoint>` | 已编译的二进制 |
| `shell` | `bash <entrypoint>` (Linux/macOS) / `cmd /c <entrypoint>` (Windows) | shell 脚本包装 |

### Java solution 示例

```json
{
  "language": "java-jar",
  "entrypoint": "build/solver.jar",
  "setup": "build.sh",
  "setupWin": "build.cmd",
  "description": "Maven-built Java 21 solver"
}
```

`build.sh`：

```bash
#!/usr/bin/env bash
set -e
mvn -B -q package
mkdir -p build
cp target/solver-*.jar build/solver.jar
```

`build.cmd`（Windows）：

```cmd
@echo off
call mvn -B -q package || exit /b 1
if not exist build mkdir build
copy /Y target\solver-1.0.jar build\solver.jar
```

### Go solution 示例

```json
{
  "language": "go",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "setup": "build.sh",
  "setupWin": "build.cmd"
}
```

### C++ solution 示例

```json
{
  "language": "binary",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "setup": "build.sh",
  "setupWin": "build.cmd"
}
```

`build.sh`：

```bash
#!/usr/bin/env bash
set -e
mkdir -p build
g++ -std=c++17 -O2 src/solver.cpp -o build/solver
```

## 2. 安装三方依赖

平台**允许你用任何商业友好 license 的依赖**（MIT/BSD/Apache/MPL-2.0/PSF/HPND；不接受 GPL/AGPL）。

### Python 示例

`requirements.txt`：

```
ezdxf>=1.4.0
resvg-py>=0.3.0
Pillow>=10.0.0
```

`setup.sh`：

```bash
#!/usr/bin/env bash
set -e
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`setup.cmd`：

```cmd
@echo off
python -m venv .venv
call .venv\Scripts\activate.bat
pip install -r requirements.txt
```

然后 `manifest.json` 改用 venv 内的 Python（注意 `entrypoint` 改成包装脚本）：

```json
{
  "language": "shell",
  "entrypoint": "run.sh",
  "entrypointWin": "run.cmd",
  "setup": "setup.sh",
  "setupWin": "setup.cmd"
}
```

`run.sh`：

```bash
#!/usr/bin/env bash
source .venv/bin/activate
exec python main.py "$@"
```

`run.cmd`：

```cmd
@echo off
call .venv\Scripts\activate.bat
python main.py %*
```

## 3. 鼓励使用 AI 编码工具

这道题的考察点是「工程结果」（功能正确 + 性能档位），不是「是否手写」。**强烈鼓励** 使用 Claude Code / Copilot / Cursor / Cline 等工具完成实现。

### 进阶：用你不熟悉的语言换 +20 分

为鼓励拓展技术广度，**如果你借助 AI 工具用一门自己平时不主写的语言完成实现并通过测试，可获得 +20 分**。在你的 `manifest.json` 里加：

```json
{
  "language": "rust",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python", "Java"]
}
```

- 诚信自声明，runner 不做技术验证
- FAIL 时不加分

参考提示词：

> 我要实现 `tasks/001-dxf-region-export/problem.md` 描述的工具。请帮我用 Python + ezdxf + resvg-py 实现 `main.py`：接受 `--dxf/--drawing/--output-dir` 三个 CLI 参数，按 drawing.json 中 `drawing[].sheets[].subsheets[].subSheetRange` 列表把 DXF 中对应区域分别导出为 2048×2048 PNG，并写 output.json（schema 见 problem.md §4.3）。要求：
> - 在 `--output-dir` 下创建 `<dxf-stem>-<yyyyMMdd-HH-mm-ss>` 子目录
> - 每张 PNG 用 subsheet.id 命名
> - output.json 用 UTF-8 编码，2 空格缩进
> - 处理 80+ MB 的 DXF 时不要重复解析模型空间（参考 dxf2png 的 Recorder + rtree 思路）

不熟悉语言版提示词：

> 我平时只写 Python，从未写过 Rust。请帮我用 Rust 实现 `tasks/001-dxf-region-export/problem.md` 描述的工具。要求：
> - 一个 `Cargo.toml`，加你需要的 crate 依赖
> - 一个 `src/main.rs`，接受 `--dxf/--drawing/--output-dir` 三个 CLI 参数
> - 一个 `build.sh` 和 `build.cmd`，跑 `cargo build --release` 把 binary 拷贝到 `build/solver`
> - `manifest.json` 里加 `"unfamiliarLanguage": true, "primaryLanguages": ["Python"]`

## 4. 本地调试

在你的 solution 目录下手动跑一次：

```bash
python3 main.py --dxf ../inputs/case1/input.dxf \
                --drawing ../inputs/case1/drawing.json \
                --output-dir /tmp/my-test-out
```

看 `/tmp/my-test-out/<timestamp-subdir>/` 下是否有 PNG 和 `output.json`。

然后跑一次 runner（在 ai-minitask 仓库根目录）：

```bash
./scripts/run-all.sh 001-dxf-region-export ./path/to/my-solution
cat report.json
```
