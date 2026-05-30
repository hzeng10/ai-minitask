# C++ Runner

零三方依赖，C++17。完整 spec 见 [`../../docs/runner-design.md`](../../docs/runner-design.md)。

## 构建

**Linux / macOS：**

```bash
cd runners/cpp
make
# 产物：runners/cpp/runner
```

**Windows PowerShell（推荐 MSVC）：**

```powershell
# 在 "x64 Native Tools Command Prompt for VS 2022" 中
cd runners\cpp
.\build.ps1
# 产物：runners\cpp\runner.exe
```

**Windows cmd：**

```cmd
cd runners\cpp
build.cmd
```

如未装 MSVC 也未装 MinGW：
- MSVC 安装：`winget install Microsoft.VisualStudio.2022.BuildTools`
- MinGW 安装：`winget install MSYS2.MSYS2` → MSYS2 里 `pacman -S mingw-w64-x86_64-gcc`

## 运行

```bash
./runners/cpp/runner \
    --solution ./my-solution \
    --task 001-dxf-region-export \
    --report ./report.json
```

或：

```bash
RUNNER=cpp ./scripts/run-all.sh 001-dxf-region-export ./my-solution
```

## 关键参数

与 Python/Go/Java runner 相同：`--solution`、`--cases`、`--task`、`--case`、`--report`、`--work-dir`、`--keep-output`、`--verbose`。

## 已知局限

- Windows 上 `TerminateProcess` 不递归 kill 子进程的子进程
- Setup 脚本最长 600s 超时
- 路径含非 ASCII 字符时，Windows 上行为依赖系统 codepage（建议 chcp 65001 切到 UTF-8）
