# 评分细则

## 1. 评分的两层维度

每个测试用例（case）独立评估两件事，缺一不可：

1. **功能正确性**：runner 检查考生程序的输出是否符合契约。
2. **性能档位**：在功能正确的前提下，按 wall-clock 耗时映射到 6 级档位。

任一 case 功能验收失败 → 该 case `grade = FAIL`，不计入性能。

## 2. 功能正确性检查（每个 case 都跑）

考生程序的退出码必须为 0，且在 `--output-dir` 下：

- 恰好新增 **1 个** 子目录（命名格式不强制，推荐 `<dxf-stem>-<yyyyMMdd-HH-mm-ss>`）
- 子目录里必须有：
  - 至少 1 张 `*.png` 文件
  - 1 份 `output.json`
- PNG 总数 = drawing.json 中 `subSheetRange` 出现的次数（runner 自动计数）
- 每张 PNG：合法 PNG 文件头（`\x89PNG\r\n\x1a\n`），宽 = 高 = **2048 像素**
- `output.json` 字段完整：
  - `metadata.{outputSchemaVersion, source, dxfFile, outputDir, exportedAt, dpi, totalSheets, succeeded, failed, elapsedSeconds}`
  - `sheets[].{id, name, type, subDiscipline, floorRef, scale, pngPath, width, height, bbox{x1,y1,x2,y2}}`
- `metadata.succeeded == expectedPngCount` 且 `metadata.failed == 0`

任一不通过 → `grade = FAIL`，错误归类（见下）。

## 3. 性能档位表（每个 case 独立 6 级）

**Case 1（约 16 MB DXF）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 30 |
| A | < 50 |
| B | < 80 |
| C | < 120 |
| D | < 150 |
| FAIL | ≥ 150 |

**Case 2（约 83 MB DXF）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 80 |
| A | < 100 |
| B | < 200 |
| C | < 800 |
| D | < 1000 |
| FAIL | ≥ 1000 |

性能基线来源：dxf2png 项目 spec.md 中的 Non-Functional Requirements 实测数据。S 档相当于达到或接近 dxf2png 当前 cold-cache 性能。

档位排序：`S(0) < A(1) < B(2) < C(3) < D(4) < FAIL(5)`。

## 4. 最终档位

```
if any case.functionalPass == false:
    finalGrade = FAIL
else:
    finalGrade = max(case.grade)   # worst grade across all cases
```

例：case1 = S，case2 = B → finalGrade = B。

## 4.1 最终评分（字母档 → 数值分 + 不熟悉语言加分）

字母档转数值分：

| 字母档 | 分数 |
|---|---|
| S | 100 |
| A | 90 |
| B | 80 |
| C | 70 |
| D | 60 |
| FAIL | 不出分 |

**不熟悉语言加分（+20）：**

为鼓励考生借助 AI 编码工具拓展技术广度，如果 `manifest.json` 中自声明 `unfamiliarLanguage: true` 且 **测试通过**（finalGrade ∈ {S,A,B,C,D}），额外 +20 分。FAIL 时不加分。

```
if finalGrade == "FAIL":
    finalScore = null
    failMessage = "本次考题不通过，请继续加强练习！加油！"
else:
    baseScore = {S:100, A:90, B:80, C:70, D:60}[finalGrade]
    bonus = 20 if manifest.unfamiliarLanguage else 0
    finalScore = baseScore + bonus
```

得分示例：

| 最终档 | unfamiliarLanguage | finalScore |
|---|---|---|
| S | false | 100 |
| A | true  | 110 |
| B | true  | 100 |
| C | false | 70 |
| D | true  | 80 |
| FAIL | 任意 | （无 — 输出失败消息） |

声明方式（考生 `manifest.json`）：

```json
{
  "language": "rust",
  "entrypoint": "build/solver",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python", "Java"]
}
```

诚信自声明，runner 不做技术验证。

## 5. 数据驱动

阈值与硬超时都不写死在 runner 代码里。每个 case 的 `inputs/caseN/expected.json` 自带：

```json
{
  "caseName": "case1",
  "dxfSizeMB": 16,
  "expectedPngCount": 8,
  "expectedWidth": 2048,
  "expectedHeight": 2048,
  "hardTimeoutSec": 250,
  "gradeThresholds": {
    "S": 30, "A": 50, "B": 80, "C": 120, "D": 150
  }
}
```

`expectedPngCount` 缺失时，runner 会自动从 `drawing.json` 推断（统计 `subSheetRange` 出现次数）。

## 6. 硬超时

- case1 硬超时 250 秒（FAIL 阈值 ×1.66 余量）
- case2 硬超时 1200 秒（FAIL 阈值 ×1.2 余量）

超过硬超时 → SIGKILL（Windows: TerminateProcess） + `grade = FAIL`，错误归类 `SUBPROCESS_TIMEOUT`。

## 7. 缓存公平性

评测采用 **冷启动测量**。考生程序的任何持久化缓存：

- 必须只写入 `--output-dir` 内（runner 在每 case 跑完后会清理）；
- 写到 HOME、临时目录、`inputs/` 等其他位置的缓存可能在下一 case 前被删除；
- 跨 case 共享缓存可能被取消评分资格。

## 8. 计时口径

- 时钟：monotonic clock（Python `time.monotonic()`、Go `time.Since`、Java `System.nanoTime()`、C++ `std::chrono::steady_clock`）
- 起点：runner 调用 `spawn()` 返回后立即记录
- 终点：子进程 `wait()` 返回后立即记录
- stdout/stderr drain 在独立线程异步进行，drain 时间不计入 elapsed
- 精度：写入 report 时保留 1 位小数

## 9. 错误分类（4 runner 严格一致）

| 错误类别 | 含义 |
|---|---|
| `SUBPROCESS_TIMEOUT` | 子进程超过 `hardTimeoutSec` 未退出 |
| `SUBPROCESS_NONZERO_EXIT` | 子进程退出码 ≠ 0 |
| `SUBPROCESS_SPAWN_FAILED` | spawn 失败（找不到可执行文件等） |
| `OUTPUT_DIR_MISSING` | `--output-dir` 调用后不存在或为空 |
| `OUTPUT_DIR_TOO_MANY_SUBDIRS` | `--output-dir` 下新增的子目录数 ≠ 1 |
| `OUTPUT_JSON_MISSING` | 子目录里找不到 `output.json` |
| `OUTPUT_JSON_PARSE_ERROR` | `output.json` 不是合法 JSON |
| `OUTPUT_JSON_SCHEMA_VIOLATION` | `output.json` 缺少必填字段或字段类型错 |
| `PNG_COUNT_MISMATCH` | PNG 数量 ≠ drawing.json 推断值 |
| `PNG_FILE_UNREADABLE` | PNG 文件头不合法 |
| `PNG_DIMENSION_MISMATCH` | PNG 宽或高 ≠ 2048 |
| `MANIFEST_COUNTERS_MISMATCH` | `metadata.succeeded`/`failed` 与磁盘事实不符 |
| `RUNNER_INTERNAL_ERROR` | runner 自身崩溃，需要排查 |

## 10. 报告产物

每次评测产出一份 `report.json`（默认在当前目录），格式见 [`docs/runner-design.md`](runner-design.md) §C。
