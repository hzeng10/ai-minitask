# AI MiniTask · 平台设计文档（design.md）

> 本文档描述 AI MiniTask 平台**怎么做**（How）。**做什么**（What）见 [`spec.md`](spec.md)。

## 1. 整体架构

```
┌────────────────────────────────────────────────────────────────┐
│                       AI MiniTask 仓库                          │
│                                                                 │
│  ┌──────────┐    ┌──────────┐    ┌──────────────────────────┐ │
│  │ spec.md  │    │ design.md│    │ docs/                    │ │
│  │ (What)   │    │ (How)    │    │  manifest-format.md      │ │
│  └──────────┘    └──────────┘    │  grading.md              │ │
│                                  │  validator-spec.md       │ │
│                                  │  runner-design.md        │ │
│                                  └──────────────────────────┘ │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │ runners/ (共享 5 套，平台级)                              │ │
│  │   ┌──────┬──────┬──────┬──────┬──────┐                    │ │
│  │   │ Python│  Go  │ Java │ C++  │ Rust │                    │ │
│  │   └──────┴──────┴──────┴──────┴──────┘                    │ │
│  │        ↑ byte-identical report.json                       │ │
│  └──────────────────────────────────────────────────────────┘ │
│                          │                                      │
│                          │ --task <id>                          │
│                          ▼                                      │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │ tasks/                                                    │ │
│  │   ├── 001-dxf-region-export/   ┐                          │ │
│  │   ├── 002-...                  ├── 一题 = 一个自包含目录 │ │
│  │   └── 003-...                  ┘                          │ │
│  │        ├── problem.md      (题面)                         │ │
│  │        ├── validator.json  (验证规则，runner 读取)        │ │
│  │        ├── inputs/case{1,2}/                              │ │
│  │        ├── sample-solution/                               │ │
│  │        └── reference-solutions/                           │ │
│  └──────────────────────────────────────────────────────────┘ │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐ │
│  │ scripts/                                                  │ │
│  │   run-all.{sh,cmd,ps1}  →  按 $RUNNER 派发到 5 个 runner │ │
│  └──────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────┘
```

## 2. 关键架构决策

### 2.1 为何选「共享 runner + 每题 plugin」而非「每题独立 5 runner」

**否决方案**：每题在 `tasks/<id>/runners/` 下独立维护 5 个 runner

- ❌ 5x 代码重复，每题独立维护成本巨大
- ❌ Runner bug fix 需要扫所有题目同步
- ❌ 跨题 byte-identical 等价性失去基础

**当前方案**：runners/ 在 root，所有题共享；任务特定的验证逻辑下沉到 `tasks/<id>/validator.json`

- ✅ Runner 代码单一来源
- ✅ 新增题目不动 runner 代码（只填 validator.json + inputs + 样例）
- ✅ 跨题 + 跨语言 byte-identical 等价性可证

### 2.2 为何选「声明式 JSON validator」而非「subprocess validator」

**备选方案**：每题写一个 `validator.py`（或任何语言），runner spawn 它检查产出

- ❌ 强制评测环境装 Python（或所选语言）—— 与 runner 零三方依赖原则冲突
- ❌ Subprocess 输出可能引入跨平台抖动（编码、换行、错误码差异）
- ❌ Validator 实现可以在 5 runner 上跑出微差异

**当前方案**：`validator.json` 是声明式 spec，5 runner 各自实现"engine"解释它

- ✅ 零运行时依赖
- ✅ Spec 文件即审查对象（plain JSON，git diff 友好）
- ✅ Byte-identical 容易保证（同一份 spec、同样算法）
- ⚠️ 复杂题（图像哈希、业务规则）会触达 engine 表达能力极限 → 留给 v2

### 2.3 为何选「per-case `expected.json` + per-task `validator.json`」两份配置

- `expected.json` 是 **per-case 评分参数**（耗时阈值、硬超时、可能的 per-case override）
- `validator.json` 是 **per-task 验证规则**（题目结构层面、与 case 无关）
- 分开后，新增 case 只需复制 expected.json；新增题需写完整 validator.json

## 3. Validator Engine 接口

### 3.1 输入

Engine 在每个 case 评测时被调用：

```
validate(
    case_out_dir: 考生程序的 --output-dir 路径,
    timestamp_subdir: 候选程序新建的那个唯一子目录,
    expected: per-case expected.json 解析结果,
    validator_config: per-task validator.json 解析结果,
    inputs_dir: tasks/<id>/inputs/<case>/ 路径
) -> ValidationResult
```

### 3.2 算法（5 runner 必须按此实现）

```
function validate(...):
    # 1. 输出文件枚举（按 validator.outputFiles.extension 过滤）
    files = sorted([f for f in timestamp_subdir if f.ext == config.outputFiles.extension])

    # 2. 期望数量
    expected_count = expected[config.outputCount.fromExpected]
    if expected_count is None:
        expected_count = count_by_json_path(
            inputs_dir / config.outputCount.fallbackFromInputFile.file,
            config.outputCount.fallbackFromInputFile.countPath,
            config.outputCount.fallbackFromInputFile.endpointType,
        )
    if len(files) != expected_count:
        return error(config.outputCount.errorOnMismatch, ...)

    # 3. 文件格式 + 尺寸
    for f in files:
        magic = read_bytes(f, config.outputFiles.magicOffset, len(config.outputFiles.magicHex) / 2)
        if hex(magic) != config.outputFiles.magicHex:
            return error(config.outputFiles.errorOnFormat, file=f)

        dim = call_dimension_parser(config.outputFiles.dimensionParser, f)
        if dim != tuple(config.outputFiles.fixedDimensions):
            return error(config.outputFiles.errorOnDimensions, actual=dim, expected=fixed)

    # 4. 清单文件
    manifest_path = timestamp_subdir / config.outputManifest.filename
    if not exists(manifest_path):
        return error(config.outputManifest.errorOnMissing)
    try:
        manifest = parse_json(manifest_path)
    except JsonError as e:
        return error(config.outputManifest.errorOnParseError, parseError=str(e))

    # 5. 清单 schema
    for field in config.outputManifest.requiredFields:
        violations = check_path(manifest, field.path, field.type, field.optional)
    if violations:
        return error(config.outputManifest.errorOnSchemaViolation, violations=violations[:10])

    # 6. 业务断言
    for assertion in config.outputManifest.countersMatch:
        actual = navigate(manifest, assertion.path)
        expected_value = resolve_template(assertion.equals, {"expectedCount": expected_count})
        if actual != expected_value:
            return error(config.outputManifest.errorOnCounters, path=assertion.path,
                         actual=actual, expected=expected_value)

    return pass(png_details=[...])
```

### 3.3 内置 dimension parsers

5 runner 都必须实现这些 parser（关键字写在 `validator.outputFiles.dimensionParser`）：

| Parser 名 | 字节布局 | 输出 |
|---|---|---|
| `png-ihdr` | bytes[16:20] (BE u32) = width, bytes[20:24] (BE u32) = height | `(width, height)` |
| `fixed` | 文件无需解析；只校验存在 | `(0, 0)` (skip dimension check) |

未来扩展（v2）：

| Parser 名 | 用途 |
|---|---|
| `wav-fmt` | WAV 文件头 + fmt chunk |
| `mp4-mdhd` | MP4 视频时长 |

### 3.4 JSON path 语义（5 runner 必须一致）

`countPath: ["drawing", "*", "sheets", "*", "subsheets", "*", "subSheetRange"]` 解释：

- 起始：root document
- `"drawing"`：进入 key=drawing 的字段
- `"*"`（在 array 上下文）：每个元素都展开（笛卡尔积）
- `"sheets"` / `"subsheets"` / `"subSheetRange"`：进入对应 key
- 末端 `endpointType: "object"`：count 末端为 object 的元素数

伪代码：

```
function count_by_json_path(file, path, endpoint_type):
    node = parse_json(file)
    queue = [node]
    for step in path:
        next_queue = []
        if step == "*":
            for n in queue:
                if isinstance(n, list): next_queue.extend(n)
                # if n is dict or scalar, skip
        else:
            for n in queue:
                if isinstance(n, dict) and step in n:
                    next_queue.append(n[step])
        queue = next_queue
    if endpoint_type == "object":
        return sum(1 for n in queue if isinstance(n, dict))
    if endpoint_type == "any":
        return len(queue)
```

### 3.5 字段类型 mini-DSL

`type: "..."` 在 `requiredFields[].type` 中的语法：

| 表达式 | 含义 |
|---|---|
| `"object"` | JSON object |
| `"array"` | JSON array |
| `"string"` | JSON string |
| `"integer"` | JSON number 且 `value == floor(value)` |
| `"number"` | JSON number（任意） |
| `"boolean"` | JSON bool |
| `"null"` | JSON null |
| `"X\|Y"` | X 或 Y（如 `"string\|null"`） |

`path` 语法：

- `"foo.bar"` —— 嵌套 object key
- `"foo[].bar"` —— 数组每个元素的 bar 字段
- `"foo[*].bar"` —— `[*]` 是 `[]` 的别名，跟 path 主语义里的 `*` 区分清楚

## 4. 跨 Runner Byte-Identical 等价性策略

5 runner 必须满足：相同输入 → mask 易变字段后 `report.json` 文件 byte-identical。

### 4.1 关键约束

1. **字段插入顺序保序**：用有序结构体（Python dict ≥3.7 / Go OM type / Java LinkedHashMap / C++ vector<pair> / Rust Vec<(K,V)>）
2. **JSON 数字格式**：整数输出无 `.0`（如 `100`），浮点输出标准 IEEE 754 字符串
3. **字符串编码**：UTF-8，行尾 `\n`，2 空格缩进
4. **BOM 透明剥离**：所有 JSON 输入入口先剥 UTF-8 BOM
5. **多字节 UTF-8 边界**：`stdoutTail` / `stderrTail` 截断时跳到下一个 valid char boundary（避免截半 + 编码错乱）

### 4.2 易变字段 mask 列表（验证脚本中跳过对比）

- `startedAt` / `finishedAt` / `totalElapsedSeconds` / `setupElapsedSeconds`
- `cases[].elapsedSeconds` / `cases[].subprocess.elapsedSeconds`
- `cases[].caseDir` / `inputDxf` / `inputDrawing`
- `cases[].subprocess.cmd` / `cwd` / `stdoutTail` / `stderrTail`
- `cases[].outputLayout.outputDir` / `timestampSubdir`
- `runner.language` / `runner.implementation`
- `solution.path`

### 4.3 回归测试

```bash
for r in python go java cpp rust; do
  RUNNER=$r ./scripts/run-all.sh <task> <solution> --case case1 --report /tmp/$r.json
done
python3 tools/diff-reports.py /tmp/{python,go,java,cpp,rust}.json
# 期望：mask 后 5 个文件 byte-identical
```

## 5. 进程模型

### 5.1 POSIX 子进程

每个 runner 在 POSIX 上的子进程模型：

1. `pipe()` × 3：stdout、stderr、self-pipe（用来识别 exec 失败 vs 正常 exit）
2. `fork()`
3. Parent 立刻 `setpgid(child_pid, child_pid)`（race-close 第一次）
4. Child:
   - `setpgid(0, 0)` 再做一次（race-close 第二次，赢者通吃）
   - `dup2` stdout/stderr 到 pipe
   - self-pipe 留 write end，设 `FD_CLOEXEC`
   - `chdir(solution_dir)`
   - `setenv` 任务环境变量
   - `execvp(argv[0], argv)` —— 若失败，向 self-pipe 写 errno 后 `_exit(127)`
5. Parent 读 self-pipe：
   - 收到 errno → SUBPROCESS_SPAWN_FAILED
   - 收到 EOF（exec 成功后 CLOEXEC 自动 close）→ 继续等子进程
6. 超时时：`killpg(child_pg, SIGKILL)` —— **必须先 `getpgid(pid) != getpgrp()` 验证**，避免误杀 runner 自己

### 5.2 Windows 子进程

1. `CreatePipe()` × 2：stdout、stderr
2. UTF-16 cmdline + env block（手工按 `list2cmdline` 规则转义反斜杠和引号）
3. `CreateProcessW(NULL, cmdline_w, ..., CREATE_NEW_PROCESS_GROUP | CREATE_UNICODE_ENVIRONMENT, env_block_w, cwd_w, &si, &pi)`
4. `WaitForSingleObject(pi.hProcess, timeout_ms)`
5. 超时 `TerminateProcess(pi.hProcess, 1)`
6. 已知局限：`TerminateProcess` 不递归 kill 孙进程（spec.md §8 中声明，文档化的已知局限）

### 5.3 计时口径

- `t0 = monotonic_now()` 在 spawn 返回之后立即（5 runner 一致）
- `t1 = monotonic_now()` 在 wait 返回之后立即
- `elapsed = t1 - t0`，**不**等待 stdout/stderr drain
- Drain 用独立线程，在 elapsed 计算之后 `join(timeout=2s)` —— 不计入 elapsed

## 6. 错误传播链

```
考生程序产出问题
    ↓
runner 的 evaluate_case() 检测到
    ↓
validator engine 返回结构化错误：
    {
      "category": "PNG_DIMENSION_MISMATCH",
      "message": "uuid-3.png is 1024x2048, expected 2048x2048",
      "context": {"file": "uuid-3.png", "actual": [1024, 2048]}
    }
    ↓
case_result.error = ...
    ↓
report.json.cases[i].error
    ↓
summary.finalGrade = "FAIL"
summary.failMessage = "本次考题不通过，请继续加强练习！加油！"
    ↓
控制台一句话总结：
  "Final grade : FAIL (case1 failed: PNG_DIMENSION_MISMATCH)"
  "Result      : 本次考题不通过，请继续加强练习！加油！"
```

## 7. 关键源文件参考表

| 契约 / 决策 | 实现位置 |
|---|---|
| Solution manifest 解析 | 各 runner 的 LANG_TABLE / LangDispatch.* |
| Validator engine（v1） | 各 runner 内 evaluate_case + 内置 PNG/DXF 函数；v2 后下沉到 validator engine 模块 |
| 子进程 spawn + 超时 | 各 runner 的 run_subprocess（POSIX：fork+execvp+self-pipe；Win：CreateProcessW） |
| OrderedMap / OM / LinkedHashMap | 各 runner 内的有序结构体类型，保字段插入顺序 |
| BOM 剥离 | parse_json 入口（Java/C++/Rust）+ Go stripBOM 辅助 + Python utf-8-sig |
| 6 级评分 + 数值分 + +20 加分 | 各 runner 内 grade_from_elapsed / Grading.gradeFromElapsed |
| FAIL 中文消息 | 常量 `FAIL_MESSAGE_CN = "本次考题不通过，请继续加强练习！加油！"` |

## 8. 演进路径

### v1（当前实现）

- 5 runner 共享 + 声明式 validator.json
- 适合"产 N 个固定格式文件 + 一个清单"型题目

### v2（计划）

- **Subprocess validator fallback**：validator.json 中允许 `customValidator: {"language": "python", "entrypoint": "validate.py"}`，runner spawn 它跑额外检查（图像 hash、业务规则）
- **更多 dimension parser**：wav-fmt、mp4-mdhd 等
- **`type` DSL 扩展**：`"string@regex(...)"`、`"integer@range(0..2048)"` 等

### v3（远期）

- **多 case 并发评测**：当前是串行（便于 wall-clock 测量），未来 case 之间可并发跑（性能档需要重新校准）
- **沙箱化**：考生程序在 container / cgroup 内跑，防止恶意行为
- **缓存共享检测**：runner 主动监控考生跨 case 的缓存读写，自动发现违规行为

## 9. 设计原则总结

1. **三契约分离**：考生 / 出题方 / 评测方各自只关心自己契约的内容
2. **声明优于代码**：能用 JSON 配置表达的，不写代码
3. **5 runner 等价是金标准**：任何重构后必须 byte-identical
4. **零三方依赖**（runner 侧）：评测环境一键运行
5. **跨平台对称**：Linux/macOS/Windows 行为一致，Windows 上的已知局限文档化
6. **错误归类语义稳定**：13 类 category 即合同，扩 / 改要走文档评审
