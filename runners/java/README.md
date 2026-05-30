# Java Runner (JDK 21)

零三方依赖，**严格要求 JDK 21**（runner 启动时自检，非 21 会直接退出 2）。完整 spec 见 [`../../docs/runner-design.md`](../../docs/runner-design.md)。

## 安装 JDK 21

**Linux：** `sudo apt-get install openjdk-21-jdk`
**macOS：** `brew install openjdk@21`
**Windows：** `winget install Microsoft.OpenJDK.21`

## 构建

**Linux / macOS：**

```bash
cd runners/java
./build.sh
# 产物：runners/java/runner.jar
```

**Windows PowerShell：**

```powershell
cd runners\java
.\build.ps1
# 产物：runners\java\runner.jar
```

**Windows cmd：**

```cmd
cd runners\java
build.cmd
```

## 运行

```bash
java -jar runners/java/runner.jar \
    --solution ./my-solution \
    --task 001-dxf-region-export \
    --report ./report.json
```

或：

```bash
RUNNER=java ./scripts/run-all.sh 001-dxf-region-export ./my-solution
```

## 关键参数

与 Python/Go runner 相同：`--solution`、`--cases`、`--task`、`--case`、`--report`、`--work-dir`、`--keep-output`、`--verbose`。

## 依赖关系

- JDK 21：`Process.onExit()`、virtual threads (`Thread.ofVirtual()`)、records、pattern matching for switch
- 仅 java.base + java.logging（无额外模块依赖）
- **不引入** javax.json / jackson / gson / 任何第三方库

## 已知局限

- Windows 上 `destroyForcibly()` 不递归 kill 子进程的子进程
- Setup 脚本最长 600s 超时
