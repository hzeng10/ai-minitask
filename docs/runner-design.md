# 跨语言 Runner 设计文档

本平台提供 4 套语义等价的评测 runner（Python / Go / Java / C++）。本文档定义它们共享的 **算法**、**报告格式** 与 **错误归类**，确保 4 套实现的输出（去除易变字段后）byte-identical。

本文档面向 **runner 维护者**。考生侧契约见 [`manifest-format.md`](manifest-format.md) 与各题目的 `problem.md`。

---

## A. Runner 通用算法

### A.1 命令行接口（4 个 runner 完全一致）

```
runner --solution <path>          # 必填：考生 solution 目录（含 manifest.json）
       --cases <dir>              # 可选：cases 根目录，默认 ./inputs（相对当前任务）
       --case <name>              # 可选：只跑某个 case（可重复）
       --task <task-id>           # 可选：任务 ID（默认 001-dxf-region-export）；
                                  #       与 --cases 二选一即可
       --report <path>            # 可选：评分报告输出路径，默认 ./report.json
       --work-dir <dir>           # 可选：考生临时输出目录根，默认系统 temp
       --keep-output              # 可选：保留考生产出 PNG/JSON（默认评测后删除）
       --verbose                  # 可选：把考生 stdout/stderr 透传到 runner 终端
```

### A.2 端到端流程

```
function evaluate_case(solution_dir, case_dir, work_root) -> CaseResult:
    # 1. 读 expected.json
    expected = read_json(case_dir / "expected.json")
    # gradeThresholds = {"S": 30, "A": 50, "B": 80, "C": 120, "D": 150}
    # hardTimeoutSec   = 250 (case1) / 1200 (case2)

    # 2. 读考生 manifest.json
    manifest = read_json(solution_dir / "manifest.json")
    entrypoint = manifest["entrypointWin"] if is_windows() and manifest.has("entrypointWin")
                 else manifest["entrypoint"]

    # 3. 准备隔离输出目录
    case_out = work_root / random_uuid()
    mkdir_p(case_out)

    # 4. 组装命令
    cmd = build_cmd(manifest["language"], solution_dir, entrypoint)
    cmd += ["--dxf", case_dir/"input.dxf",
            "--drawing", case_dir/"drawing.json",
            "--output-dir", case_out]
    cmd += manifest.get("args", [])

    # 5. spawn + 计时
    env = os_env + manifest.get("env", {})
    t0 = monotonic_now()
    proc = spawn(cmd, cwd=solution_dir, env=env,
                 stdout=PIPE, stderr=PIPE,
                 process_group=NEW)   # for clean kill on timeout
    try:
        exit_code = proc.wait(expected.hardTimeoutSec)
        timed_out = False
    except TimeoutError:
        proc.kill()  # SIGKILL on Posix / TerminateProcess on Windows
        timed_out = True
        exit_code = -1
    elapsed = monotonic_now() - t0

    # 6. 校验
    if timed_out:
        return fail(SUBPROCESS_TIMEOUT, elapsed)
    if exit_code != 0:
        return fail(SUBPROCESS_NONZERO_EXIT, elapsed, exit_code, stderr_tail)

    subdirs = [d for d in case_out.iterdir() if d.is_dir()]
    if len(subdirs) != 1:
        return fail(OUTPUT_DIR_TOO_MANY_SUBDIRS, elapsed, len(subdirs))
    ts_dir = subdirs[0]

    out_json_path = ts_dir / "output.json"
    if not out_json_path.exists():
        return fail(OUTPUT_JSON_MISSING, elapsed)
    try:
        out_manifest = read_json(out_json_path)
    except JsonError as e:
        return fail(OUTPUT_JSON_PARSE_ERROR, elapsed, str(e))

    schema_errs = validate_output_schema(out_manifest)
    if schema_errs:
        return fail(OUTPUT_JSON_SCHEMA_VIOLATION, elapsed, schema_errs)

    pngs = [f for f in ts_dir.iterdir() if f.name.lower().endswith(".png")]
    if len(pngs) != expected.expectedPngCount:
        return fail(PNG_COUNT_MISMATCH, elapsed,
                    actual=len(pngs), expected=expected.expectedPngCount)

    png_details = []
    for p in pngs:
        try:
            w, h = read_png_dimensions(p)
        except PngHeaderError as e:
            return fail(PNG_FILE_UNREADABLE, elapsed, p.name, str(e))
        ok = (w == expected.expectedWidth and h == expected.expectedHeight)
        png_details.append({"file": p.name, "width": w, "height": h, "ok": ok})
        if not ok:
            return fail(PNG_DIMENSION_MISMATCH, elapsed, p.name, w, h)

    if out_manifest.metadata.succeeded != expected.expectedPngCount or
       out_manifest.metadata.failed != 0:
        return fail(MANIFEST_COUNTERS_MISMATCH, elapsed, ...)

    # 7. 评级
    grade = grade_from_elapsed(elapsed, expected.gradeThresholds)
    return CaseResult(pass=true, grade=grade, elapsed=elapsed, png_details=...)


function evaluate_all(solution_dir, cases) -> Report:
    results = [evaluate_case(...) for case in cases]
    if any(r.pass == false for r in results):
        final = "FAIL"
    else:
        final = max(r.grade for r in results)   # worst across cases
    return Report(results, final_grade=final, ...)
```

### A.3 评级函数（数据驱动 6 级）

```
function grade_from_elapsed(seconds, thresholds):
    if seconds < thresholds["S"]: return "S"
    if seconds < thresholds["A"]: return "A"
    if seconds < thresholds["B"]: return "B"
    if seconds < thresholds["C"]: return "C"
    if seconds < thresholds["D"]: return "D"
    return "FAIL"
```

档位排序：`S(0) < A(1) < B(2) < C(3) < D(4) < FAIL(5)`。

### A.4 output.json schema 校验（runner 内置最小子集）

不引入完整 JSON Schema 库。只校验：

| 路径 | 类型 | 必填 |
|---|---|---|
| `metadata` | object | 是 |
| `metadata.totalSheets` | int | 是 |
| `metadata.succeeded` | int | 是 |
| `metadata.failed` | int | 是 |
| `metadata.elapsedSeconds` | number | 否 |
| `sheets` | array | 是 |
| `sheets[].id` | string | 是 |
| `sheets[].pngPath` | string \| null | 是 |
| `sheets[].width` | int | 是 |
| `sheets[].height` | int | 是 |
| `sheets[].bbox.{x1,y1,x2,y2}` | number | 是 |

业务断言：

- `metadata.succeeded == expectedPngCount && metadata.failed == 0`
- `len(sheets) == expectedPngCount`
- 每张 `sheets[].width == 2048 && height == 2048`

### A.5 PNG 尺寸的判定（4 runner 通用）

PNG 文件头固定布局：

```
Bytes  0..7 : magic = 89 50 4E 47 0D 0A 1A 0A    ("\x89PNG\r\n\x1a\n")
Bytes  8..11: IHDR length = 00 00 00 0D          (always 13)
Bytes 12..15: chunk type = 49 48 44 52           ("IHDR")
Bytes 16..19: WIDTH  (big-endian uint32)
Bytes 20..23: HEIGHT (big-endian uint32)
Bytes 24    : bit depth
...
```

算法：

```
function read_png_dimensions(path) -> (uint32, uint32):
    bytes = read_first_n_bytes(path, 24)
    if len(bytes) < 24: raise PngHeaderError("file too short")
    if bytes[0:8]  != b"\x89PNG\r\n\x1a\n": raise PngHeaderError("bad magic")
    if bytes[12:16] != b"IHDR":            raise PngHeaderError("not IHDR")
    width  = (b[16]<<24)|(b[17]<<16)|(b[18]<<8)|b[19]
    height = (b[20]<<24)|(b[21]<<16)|(b[22]<<8)|b[23]
    return (width, height)
```

约 30 行可在任何语言实现，无外部依赖。

### A.6 错误归类（4 runner 严格一致）

见 [`grading.md`](grading.md) §9。

### A.7 计时口径

- 单调时钟（Python `time.monotonic`、Java `System.nanoTime`、Go `time.Now/time.Since`、C++ `std::chrono::steady_clock`）
- `t0` = `spawn()` 返回后立即；`t1` = `wait()` 返回后立即；`elapsed = t1 - t0`
- stdout/stderr drain 异步进行，不计入 elapsed
- 子进程的 fork / JVM 启动 / 任何冷启动开销 **都计入** elapsed（对所有人公平）

### A.8 缓存隔离

每个 case 跑完后，runner 清理：

- `inputs/**/*.cache`、`inputs/**/*.dxf2png-cache-v2`
- `inputs/**/__pycache__/`
- 不动 HOME 与 solution 目录内部

注入环境变量 `DXF2PNG_CACHE_DIR=<case_out>` 让识别该变量的程序把 sidecar 写到隔离目录里（不识别则 runner 不能 100% 保证隔离 —— 题面有声明）。

---

## B. 各语言 Runner 实现要点

### B.1 Python（`runners/python/runner.py`）

- 单文件，零三方依赖
- Python 3.10+
- 用 `pathlib.Path` 处理路径（天然跨平台）
- 子进程：`subprocess.Popen` + `proc.wait(timeout=...)`
- 计时：`time.monotonic()`
- JSON：`json` 标准库（`ensure_ascii=False, indent=2`）
- PNG 头：`struct.unpack(">II", header[16:24])`
- Windows：`subprocess.CREATE_NEW_PROCESS_GROUP` + `signal.CTRL_BREAK_EVENT` 优雅终止

### B.2 Go（`runners/go/`）

- 多文件，零三方依赖（`go.mod` 只声明 module）
- Go 1.21+
- 子进程：`exec.CommandContext(ctx, ...)` + `context.WithTimeout`（自动 SIGKILL/TerminateProcess）
- 计时：`time.Since(t0)`
- JSON：`encoding/json` + `map[string]interface{}` 类型断言
- PNG 头：`binary.BigEndian.Uint32(buf[16:20])`

### B.3 Java（`runners/java/src/com/aiminitask/runner/`）

- JDK **21**（严格自检 `Runtime.version().feature() == 21`）
- 零三方依赖（`javax.json` 不在 JDK 中，不引入）
- 主类：`com.aiminitask.runner.Main`
- 手写极小 JSON 解析器（递归下降，~300 行）
- 子进程：`ProcessBuilder` + `Process.onExit().orTimeout(...)` + `destroyForcibly()`
- 计时：`System.nanoTime()`
- PNG 头：`ByteBuffer.wrap(buf).order(BIG_ENDIAN).getInt(16/20)`
- 管道 drain：JDK 21 虚拟线程 `Thread.ofVirtual().start(...)`
- 构建：`javac --release 21 -d build src/.../*.java` 打 jar

### B.4 C++（`runners/cpp/runner.cpp`）

- 单文件，C++17，零三方依赖
- POSIX：`fork`+`execvp`+`waitpid`；Windows：`CreateProcessW`+`WaitForSingleObject`+`TerminateProcess`
- 计时：`std::chrono::steady_clock`
- JSON：手写递归下降解析器
- PNG 头：手动按字节移位组装 uint32
- 路径：`std::filesystem::path`（Windows 上调 `.wstring()` 给 `CreateProcessW`）

---

## C. 统一 Report 格式

参见 [`grading.md`](grading.md) §10。完整 schema：

```jsonc
{
  "schemaVersion": "1.0.0",
  "task": "001-dxf-region-export",
  "runner": {
    "language": "python",
    "version": "1.0.0",
    "implementation": "ai-minitask/runners/python/runner.py"
  },
  "solution": {
    "path": "/abs/path/to/solution",
    "language": "python",
    "entrypoint": "main.py",
    "manifestRaw": { ... }
  },
  "startedAt": "2026-05-30T13:42:01Z",
  "finishedAt": "...",
  "totalElapsedSeconds": 114.3,
  "setupElapsedSeconds": 2.1,            // 不计入 case grading
  "cases": [
    {
      "caseName": "case1",
      "caseDir": "...",
      "inputFiles": ["...", "..."],     // validator.json inputs.files 解析出的输入文件绝对路径
      "expected": { ... },               // 原样 echo expected.json
      "subprocess": {
        "cmd": ["python3", "...", "--dxf", "...", ...],
        "cwd": "...",
        "exitCode": 0,
        "timedOut": false,
        "stdoutTail": "...",             // 末尾 4 KiB
        "stderrTail": "...",
        "elapsedSeconds": 28.4
      },
      "outputLayout": {
        "outputDir": "...",
        "timestampSubdir": "input-20260530-13-42-29",
        "subdirCount": 1
      },
      "checks": {
        "exitCodeZero":      { "ok": true, "actual": 0, "expected": 0 },
        "hasTimestampDir":   { "ok": true, "actual": 1, "expected": 1 },
        "hasOutputJson":     { "ok": true },
        "outputJsonValid":   { "ok": true },
        "pngCount":          { "ok": true, "actual": 8, "expected": 8 },
        "pngDimensions": {
          "ok": true,
          "expectedWidth": 2048,
          "expectedHeight": 2048,
          "details": [
            { "file": "uuid-1.png", "width": 2048, "height": 2048, "ok": true }
          ]
        },
        "manifestSucceeded": { "ok": true, "actual": 8, "expected": 8 },
        "manifestFailed":    { "ok": true, "actual": 0, "expected": 0 }
      },
      "pass": true,
      "grade": "S",
      "elapsedSeconds": 28.4,
      "error": null
    }
  ],
  "summary": {
    "totalCases": 2,
    "passedCases": 2,
    "failedCases": 0,
    "perCaseGrades": ["S", "A"],
    "finalGrade": "A",
    "finalGradeReason": "lowest grade across all cases",

    "baseScore": 90,                       // {S:100, A:90, B:80, C:70, D:60}[finalGrade]; null on FAIL
    "unfamiliarLanguage": false,           // echoed from manifest.unfamiliarLanguage (default false)
    "unfamiliarLanguageBonus": 0,          // 20 if unfamiliarLanguage && finalGrade != FAIL else 0
    "finalScore": 90,                      // baseScore + bonus; null on FAIL
    "failMessage": null                    // "本次考题不通过，请继续加强练习！加油！" when FAIL, else null
  }
}
```

**FAIL 时的 summary 示例：**

```jsonc
"summary": {
  "totalCases": 2, "passedCases": 1, "failedCases": 1,
  "perCaseGrades": ["S", "FAIL"], "finalGrade": "FAIL",
  "finalGradeReason": "case2 failed: PNG_DIMENSION_MISMATCH",
  "baseScore": null,
  "unfamiliarLanguage": false,
  "unfamiliarLanguageBonus": 0,
  "finalScore": null,
  "failMessage": "本次考题不通过，请继续加强练习！加油！"
}
```

**S + unfamiliarLanguage=true 的满分示例：finalScore = 100 + 20 = 120。**

失败 case 的 `error` 字段：

```jsonc
{
  "error": {
    "category": "PNG_DIMENSION_MISMATCH",
    "message": "uuid-3.png is 1024x2048, expected 2048x2048",
    "context": { "file": "uuid-3.png", "actual": [1024, 2048] }
  },
  "grade": "FAIL",
  "pass": false
}
```

### Report 输出约定

- UTF-8 编码（`ensure_ascii=False` 等效）
- 2 空格缩进
- 行结尾 `\n`（即使在 Windows）
- 字段顺序与本文档列出的顺序一致（4 runner 必须一致）

---

## D. 等价性回测

4 runner 修改后，用 `reference-solutions/dxf2png-wrapper` 跑 case1 并对比 report.json：

```
mask_volatile() {
    jq 'del(.startedAt, .finishedAt, .totalElapsedSeconds,
            .setupElapsedSeconds, .cases[].elapsedSeconds,
            .cases[].subprocess.elapsedSeconds, .cases[].subprocess.cwd,
            .cases[].subprocess.cmd, .cases[].outputLayout,
            .solution.path, .solution.manifestRaw)' "$1"
}
diff <(mask_volatile py.json) <(mask_volatile go.json) || echo "BREAKS EQUIVALENCE"
```

任意两份 mask 后的 report 应当 byte-identical。

---

## E. 风险与已知局限

| 场景 | 处理 |
|---|---|
| Windows 上 `TerminateProcess` 不递归杀孙子进程 | 已知局限；建议考生避免长时间 detached subprocess。runner 在记日志时透明声明。 |
| 子进程 OOM 被 OS kill | exit code = 137 (Linux) 或 STATUS_BREAKPOINT (Windows)，归类 `SUBPROCESS_NONZERO_EXIT` |
| 输出 PNG 内容正确性 | runner **不**做视觉对比；只校验"是合法 PNG + 尺寸对"。后续版本可加图像 hash 对比。 |
| 时间戳子目录命名格式 | runner 不解析格式，只校验"恰好新增 1 个子目录" |
