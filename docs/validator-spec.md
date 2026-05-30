# validator.json Schema 规范

> 本文档定义每道题的 `validator.json` 的完整 schema。Runner 据此驱动 case 级检查；任何 5 runner 实现都必须遵守此 spec 确保 byte-identical 输出。

## 1. 文件位置

`tasks/<task-id>/validator.json` —— 每题一份。

## 2. 顶层结构

```jsonc
{
  "schemaVersion": "1.0.0",
  "description": "...",             // 可选，人类阅读用，runner 忽略
  "inputs":         { ... },         // §3
  "outputFiles":    { ... },         // §4
  "outputCount":    { ... },         // §5
  "outputManifest": { ... }          // §6
}
```

所有 4 个对象都是必填。

## 3. `inputs`：考生程序的输入

```jsonc
{
  "inputs": {
    "files": [
      { "name": "input.dxf",    "flag": "--dxf" },
      { "name": "drawing.json", "flag": "--drawing" }
    ],
    "outputDirFlag": "--output-dir"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `files` | ✓ | 数组，定义 runner 调用考生程序时注入的所有 `--xxx <path>` 参数；按顺序拼接到 cmd 末尾（再加 `--output-dir`） |
| `files[].name` | ✓ | 在 `tasks/<id>/inputs/<case>/` 下的文件名（runner 据此构造绝对路径） |
| `files[].flag` | ✓ | 传给考生程序的 CLI flag |
| `outputDirFlag` | ✓ | 默认 `--output-dir`，runner 据此传 case 隔离输出目录 |

## 4. `outputFiles`：产出文件校验

```jsonc
{
  "outputFiles": {
    "extension": ".png",
    "magicHex": "89504E470D0A1A0A",
    "magicOffset": 0,
    "dimensionParser": "png-ihdr",
    "fixedDimensions": [2048, 2048],
    "errorOnFormat": "PNG_FILE_UNREADABLE",
    "errorOnDimensions": "PNG_DIMENSION_MISMATCH"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `extension` | ✓ | 大小写不敏感的后缀；runner 在 timestamp 子目录里按此过滤 |
| `magicHex` | 可选 | 文件头 magic bytes（hex 字符串，无 `0x`、无空格）；runner 读取 `magicOffset` 起的若干字节比对 |
| `magicOffset` | 可选 | magic bytes 在文件中的字节偏移，默认 0 |
| `dimensionParser` | 可选 | 内置 parser 名（见 §4.1）；缺省 = 不解析尺寸 |
| `fixedDimensions` | 可选 | `[width, height]`；如果存在，runner 校验 parser 解出的尺寸严格相等 |
| `errorOnFormat` | ✓ if magic | magic 不匹配时归类的错误码 |
| `errorOnDimensions` | ✓ if fixedDimensions | 尺寸不匹配时归类的错误码 |

### 4.1 内置 dimension parsers（v1）

| 名称 | 解析方法 | 输出 |
|---|---|---|
| `png-ihdr` | 读 24 字节，bytes[16:20] = width (BE u32)，bytes[20:24] = height (BE u32) | `(width, height)` |
| `fixed` | 不解析；仅校验文件存在 | `(0, 0)` —— skip 尺寸对比 |

未来扩展（v2 / v3）：`wav-fmt`、`mp4-mdhd`、`gif-lsd` 等。新增 parser 必须 5 runner 同步实现。

## 5. `outputCount`：期望产出数量

```jsonc
{
  "outputCount": {
    "fromExpected": "expectedPngCount",
    "fallbackFromInputFile": {
      "file": "drawing.json",
      "countPath": ["drawing", "*", "sheets", "*", "subsheets", "*", "subSheetRange"],
      "endpointType": "object"
    },
    "errorOnMismatch": "PNG_COUNT_MISMATCH"
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `fromExpected` | ✓ | `expected.json` 中保存期望计数的字段名 |
| `fallbackFromInputFile` | 可选 | `fromExpected` 字段值为 `null` 时的 fallback 来源 |
| `fallbackFromInputFile.file` | ✓ if fallback | `inputs/<case>/` 下的文件名 |
| `fallbackFromInputFile.countPath` | ✓ if fallback | JSON path（见 §5.1） |
| `fallbackFromInputFile.endpointType` | ✓ if fallback | path 末端值的类型断言（`object` / `array` / `any`） |
| `errorOnMismatch` | ✓ | 实际产出数 ≠ 期望数时归类的错误码 |

### 5.1 JSON path 语义

`countPath: ["drawing", "*", "sheets", "*", "subsheets", "*", "subSheetRange"]`

逐步解释：

1. 起始：解析 JSON 文件的 root
2. `"drawing"`：进入 key=drawing 的字段
3. `"*"`：当前节点必须是 array，**对数组每个元素都展开**（结果集变大）
4. 继续 `"sheets"` 进入 key=sheets，再 `"*"` 展开数组……
5. 末端 `"subSheetRange"`：每个 subsheet 内 key=subSheetRange 的值

末端的 `endpointType`：

| 值 | 含义 |
|---|---|
| `"object"` | 末端值是 JSON object 才计数 |
| `"array"` | 末端值是 JSON array 才计数 |
| `"any"` | 任何非缺失值都计数（含 null、scalar） |

### 5.2 计数算法（5 runner 必须按此实现）

```
function count_by_json_path(file, path, endpoint_type):
    nodes = [parse_json(file)]
    for step in path:
        next_nodes = []
        if step == "*":
            for n in nodes:
                if isinstance(n, list):
                    next_nodes.extend(n)
                # non-list values are dropped (this step requires array context)
        else:
            for n in nodes:
                if isinstance(n, dict) and step in n:
                    next_nodes.append(n[step])
                # non-dict or missing key → drop
        nodes = next_nodes
    return sum(1 for n in nodes if matches_type(n, endpoint_type))
```

## 6. `outputManifest`：清单文件校验

```jsonc
{
  "outputManifest": {
    "filename": "output.json",
    "errorOnMissing": "OUTPUT_JSON_MISSING",
    "errorOnParseError": "OUTPUT_JSON_PARSE_ERROR",
    "errorOnSchemaViolation": "OUTPUT_JSON_SCHEMA_VIOLATION",
    "errorOnCounters": "MANIFEST_COUNTERS_MISMATCH",
    "requiredFields": [
      { "path": "metadata.totalSheets", "type": "integer" },
      ...
    ],
    "countersMatch": [
      { "path": "metadata.succeeded", "equals": "{expectedCount}" },
      { "path": "metadata.failed",    "equals": 0 }
    ]
  }
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `filename` | ✓ | 清单文件名（通常 `output.json`） |
| `errorOnMissing` / `errorOnParseError` / `errorOnSchemaViolation` / `errorOnCounters` | ✓ | 各检查失败时的错误码 |
| `requiredFields` | ✓ | 字段必填 + 类型断言列表 |
| `countersMatch` | 可选 | 业务断言（数字相等比对） |

### 6.1 `requiredFields[]` 项语法

```jsonc
{ "path": "metadata.totalSheets", "type": "integer", "optional": false }
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `path` | ✓ | JSON path（见 §6.2） |
| `type` | ✓ | 类型断言（见 §6.3） |
| `optional` | 可选 | `true` = 字段缺失不报错；缺失但存在时仍需类型对；默认 `false` |

> **`optional` 语义边界（v1）**：`optional: true` **只在路径的目标字段缺失时**生效，**不对路径中段的 explicit `null` 生效**。例如 path = `metadata.elapsedSeconds`、type = `"number|null"`、optional = true：
> - `metadata` key **不存在** → silent skip ✓
> - `metadata: null`（key 存在但值为 null）→ 报 `$.metadata: expected object, got null`（**不**因为 optional 而跳过）
> - `metadata.elapsedSeconds` key 不存在 → silent skip ✓
> - `metadata.elapsedSeconds: null` → type `"number|null"` 接受 → ✓
>
> 这意味着如果你想允许 `metadata` 整个为 `null`，应在 `metadata` 字段上加 `"type": "object|null"`，而**不是**仅在叶节点用 `optional`。该约定 5 runner 实现完全一致。

### 6.2 `requiredFields[].path` 语法

`path` 不是 §5.1 的 `countPath` 数组，而是字符串：

| 表达式 | 解释 |
|---|---|
| `"metadata"` | 顶层 key=metadata |
| `"metadata.totalSheets"` | 嵌套 object key |
| `"sheets"` | 顶层 key=sheets（须是 array） |
| `"sheets[]"` | sheets 数组本身（与 `"sheets"` 在 type 检查上等价） |
| `"sheets[].id"` | sheets 数组每个元素的 id 字段 |
| `"sheets[].bbox.x1"` | sheets 数组每个元素的 bbox.x1 |

对带 `[]` 的 path，runner 应**对数组每个元素都做类型断言**，任一不通过即报 violation。

### 6.3 `requiredFields[].type` mini-DSL

| 类型 | JSON 含义 |
|---|---|
| `"object"` | object `{...}` |
| `"array"` | array `[...]` |
| `"string"` | string `"..."` |
| `"integer"` | number 且 `value == floor(value)`（见 §6.3.1 范围限制） |
| `"number"` | number（包括浮点） |
| `"boolean"` | bool（true/false） |
| `"null"` | null |
| `"X\|Y"` | X 或 Y 之一（如 `"string\|null"`） |

可以叠加 `optional: true` 表示字段可缺失。

### 6.3.1 整数范围限制

5 个 runner 中除 Python 外，JSON 数字统一按 IEEE 754 double 解析（Go `float64` / Java `Double` / C++ `double` / Rust `f64`）。这意味着：

- **安全范围**：`|value| ≤ 2^53 - 1` (≈ 9.0 × 10^15)
- 超出此范围的 "integer" 值会丢失精度，5 runner 的 `value == floor(value)` 判定可能产生**不一致结果**
- 出题方在设计 schema 时，应避免在 `"type": "integer"` 字段上要求超出此范围的取值（典型场景：纳秒级时间戳、文件大小 bytes 等）

如果题目必须使用大整数，可改用 `"type": "string"` 把整数作为字符串传递，由考生程序保证精度。

### 6.4 `countersMatch[]` 语法

```jsonc
{ "path": "metadata.succeeded", "equals": "{expectedCount}" }
{ "path": "metadata.failed",    "equals": 0 }
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `path` | ✓ | JSON path（同 §6.2，但**不**支持 `[]` 数组通配） |
| `equals` | ✓ | 期望值（见 §6.5 模板） |

### 6.5 `equals` 模板变量

`equals` 可以是字面量，也可以是 `{variable}` 模板：

| 变量 | 解释 |
|---|---|
| `{expectedCount}` | 当前 case 的期望产出数（来自 `outputCount` 决定的数） |

字面量优先匹配 JSON 类型：

- `"equals": 0` → 期望 integer 0
- `"equals": "S"` → 期望 string "S"
- `"equals": true` → 期望 boolean true
- `"equals": "{expectedCount}"` → 期望 integer = current expected count

### 6.6 `countersMatch` 失败时的错误消息格式

当任一 `countersMatch` 规则未通过，runner 必须按以下统一格式产出错误消息，5 runner byte-identical：

```
output.json {path}={actual}, expected {expected}
```

其中 `actual` / `expected` 的字符串渲染规则（避免语言原生数字类型差异）：

| JSON 类型 | 渲染 |
|---|---|
| `null` | `null` |
| `true` / `false` | `true` / `false` |
| 数字（整数性）`isfinite(n) ∧ n == floor(n) ∧ \|n\| < 1e17` | 按整数渲染（如 `8.0` → `"8"`、`8` → `"8"`） |
| 数字（非整数）| 默认浮点渲染（语言原生）|
| 字符串 | 不加引号原样 |
| array | 占位符 `[array]` |
| object | 占位符 `[object]` |
| missing/unset | `(missing)` |

这条规则消解了 Python `int` vs `float` / Go `float64` 默认 `%v` / Java `Double.toString()` / C++ `std::to_string(double)` / Rust `Display for f64` 的渲染差异。出题方在写 `validator.json` 的 `equals` 字面量时无需担心数字类型表示。

## 7. 错误码引用

`errorOnXxx` 字段的值必须是 [§5 of spec.md](../spec.md#5-错误分类13-类全平台严格一致) 列出的 13 个 category 之一。允许 task 复用相同 category 表达不同含义（如音频题用 `PNG_DIMENSION_MISMATCH` 表示音频时长不符），但建议优先复用语义相近的。

## 8. 向后兼容与必填校验

**`validator.json` 必填**：Batch C 之后，runner 启动时若 `tasks/<task-id>/validator.json` 不存在或顶层缺少 `inputs` / `outputFiles` / `outputCount` / `outputManifest` 任一字段，runner 立即退出码 2 + `RUNNER_INTERNAL_ERROR` + 明确指出缺失的字段名（5 runner 一致 fail-fast，便于出题方排错）。

**no silent fallback**：runner 不再保留 PNG/DXF 等硬编码 fallback。任何题目都必须用 `validator.json` 描述验证规则。

## 9. 完整示例：dxf2png 题

见 [`../tasks/001-dxf-region-export/validator.json`](../tasks/001-dxf-region-export/validator.json)。

## 10. 演进规划

- v1（当前）：声明式 + 内置 parser
- v2：增加 `customValidator: { language, entrypoint }` 字段，允许 fallback 到 subprocess 跑任意验证逻辑（图像 hash、业务规则）
- v3：增加 `type` 表达式（`"string@regex(...)"`、`"integer@range(0..2048)"`）
