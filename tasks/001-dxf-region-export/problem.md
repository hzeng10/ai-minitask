# 001 · DXF 区域导出

> 来源：基于 [`dxf2png`](https://github.com/) 项目的真实业务需求改编。

## 1. 题目背景

DXF（Drawing Exchange Format）是 AutoCAD 的开放图纸交换格式，单张 DXF 通常包含**整张厂区**或**整栋建筑**的所有 CAD 实体（多达数十万个图元、几十 MB 体量）。AI 数据管道在消费这些图纸时，通常需要：

1. 把整张 DXF 按 **区域**（一片配电区、一层楼、一个变电站）切片；
2. 每个区域单独渲染成 **固定尺寸的 PNG**，供下游视觉模型识别；
3. 输出一份机器可读的 **清单文件**，标明每张 PNG 的元数据（来源区域、bbox、楼层等）。

本题要求你实现这条「DXF → N 张 PNG + 1 份清单」的转换工具。

## 2. 任务

实现一个 **命令行程序**，接受 3 个参数：

| 参数 | 说明 |
|---|---|
| `--dxf <path>` | 输入 DXF 文件（AutoCAD 2013+ / R27+） |
| `--drawing <path>` | 输入 drawing.json，列出 N 个要导出的 bbox 区域 |
| `--output-dir <path>` | 输出根目录（程序需在此目录下创建子目录） |

程序需要：

1. 解析 DXF 中的所有几何实体；
2. 对 `drawing.json` 中每个 `subSheetRange` 矩形区域，导出一张 **2048×2048** 像素的 PNG（区域内容居中渲染、保持比例、不足部分用背景色填充）；
3. 在 `--output-dir` 下创建 **恰好一个新子目录**（推荐命名 `<dxf-stem>-<yyyyMMdd-HH-mm-ss>`）；
4. 把所有 PNG 和 `output.json` 都写入该子目录；
5. 退出码 0。

## 3. 输入

### 3.1 DXF 文件

- 标准 AutoCAD DXF 格式
- 文件大小可达 80+ MB
- 包含 INSERT 块、HATCH 填充、TEXT、LINE、CIRCLE、POLYLINE 等典型实体

### 3.2 drawing.json

完整 schema 见 dxf2png 项目的 `config/drawing.schema.json`。考生必须读懂的字段：

```jsonc
{
  "metadata": {
    "name": "DXF识别结果-配电",
    "description": "...",
    "discipline": "Power"
  },
  "drawing": [{
    "sheets": [{
      "id": "SHEET_001",
      "subsheets": [
        {
          "id": "1b049157-f773-48be-a906-5b1a1a0e7c00",
          "name": "一层设备布置平面图",
          "type": "电源平面图",
          "scale": "1:100",
          "subDiscipline": "设备平面图",
          "floorRef": "1F",
          "subSheetRange": {                  // ← 关键：要导出的 bbox
            "x1": 990562.2, "y1": 149256.1,   //   (x1, y1) 左下角
            "x2": 1168912.2, "y2": 275406.1   //   (x2, y2) 右上角
          }
        },
        { ... 第 2 个 subsheet ... }
      ]
    }]
  }]
}
```

**坐标约定**：`(x1, y1)` 为 bbox 左下角，`(x2, y2)` 为右上角（CAD 标准 Y 向上）。

## 4. 输出

### 4.1 目录结构

```
<output-dir>/
└── <dxf-stem>-<yyyyMMdd-HH-mm-ss>/    # 你的程序创建的新子目录
    ├── <id-1>.png                      # 每个 subsheet 一张 PNG
    ├── <id-2>.png
    ├── ...
    └── output.json
```

**PNG 命名**：考生自定，推荐用 `<subsheet.id>.png`。runner 不校验命名，只数数量与尺寸。

**子目录命名**：runner **不强校验格式**，只校验"调用前 `--output-dir` 为空、调用后恰好新增 1 个子目录"。

### 4.2 PNG 文件

- 格式：PNG（runner 通过文件头 `\x89PNG\r\n\x1a\n` 校验）
- 尺寸：**严格 2048×2048 像素**（runner 通过 IHDR chunk 校验）
- 内容：对应 bbox 区域内的 DXF 实体渲染结果
- 背景：建议深色（`#2D2D2D`，AutoCAD dark theme），但 runner 不校验颜色

### 4.3 output.json

UTF-8 编码，字段如下：

```jsonc
{
  "metadata": {
    "outputSchemaVersion": "1.0.0",
    "source": "DXF识别结果-配电",                 // 从 drawing.json metadata.name 抄
    "dxfFile": "/abs/path/to/input.dxf",
    "outputDir": "/abs/path/to/<output-dir>/<timestamp-subdir>",
    "exportedAt": "2026-05-30T13:42:01Z",         // ISO8601 UTC
    "dpi": 300,
    "totalSheets": 8,
    "succeeded": 8,
    "failed": 0,
    "elapsedSeconds": 28.4                        // 程序自测的总耗时（runner 也会单独测）
  },
  "sheets": [
    {
      "id": "1b049157-f773-48be-a906-5b1a1a0e7c00",
      "name": "一层设备布置平面图",
      "type": "电源平面图",
      "subDiscipline": "设备平面图",
      "floorRef": "1F",
      "scale": "1:100",
      "pngPath": "/abs/path/to/<id-1>.png",
      "width": 2048,
      "height": 2048,
      "bbox": {
        "x1": 990562.2, "y1": 149256.1,
        "x2": 1168912.2, "y2": 275406.1
      }
    }
    // ... 一个 subsheet 一条
  ]
}
```

字段细则：

- `metadata.succeeded` 必须 == subSheetRange 个数；`failed` 必须 == 0
- `sheets[]` 长度必须 == subSheetRange 个数
- 每个 `sheets[]` 的 `width=2048, height=2048`
- `pngPath` 用绝对路径

## 5. 验收标准

### 5.1 功能验收（任一不通过 → 该 case FAIL）

| 检查项 | 要求 |
|---|---|
| 退出码 | 0 |
| `--output-dir` 新增子目录数 | 恰好 1 |
| 子目录中 PNG 数量 | 等于 drawing.json 中 subSheetRange 个数 |
| 每张 PNG 文件头 | 合法 PNG magic |
| 每张 PNG 尺寸 | 宽=2048，高=2048 |
| output.json 存在且合法 JSON | ✓ |
| output.json 字段完整 | 见 §4.3 |
| `metadata.succeeded == N && metadata.failed == 0` | ✓ |

### 5.2 性能分档（在功能验收通过的前提下）

**两个 case 独立打分，最终档位取最差档。**

**Case 1（约 16 MB DXF，~8 个 subSheetRange）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 30 |
| A | < 50 |
| B | < 80 |
| C | < 120 |
| D | < 150 |
| FAIL | ≥ 150 |

**Case 2（约 83 MB DXF，~140 个 subSheetRange）：**

| 档位 | 耗时（秒） |
|---|---|
| S | < 80 |
| A | < 100 |
| B | < 200 |
| C | < 800 |
| D | < 1000 |
| FAIL | ≥ 1000 |

**最终档位** = `worst(case1.grade, case2.grade)`，例：case1=S, case2=B → 最终=B。

性能基线：dxf2png（Python + ezdxf + resvg）在 16 核 Windows 11 上的 cold-cache 实测耗时为 case1 ≈ 30s、case2 ≈ 66s。S 档相当于达到或接近该基线。

### 5.3 最终评分（字母档 → 数值分 + 不熟悉语言加分）

**字母档转数值分（base score）：**

| 字母档 | 分数 |
|---|---|
| S | 100 |
| A | 90 |
| B | 80 |
| C | 70 |
| D | 60 |
| FAIL | 不出分 |

**不熟悉语言加分（+20 分）：**

为了鼓励你借助 AI 编码工具拓展技术广度，**如果你用自己不熟悉的编程语言** 实现并 **通过测试用例（最终档位 ∈ {S, A, B, C, D}）**，额外获得 **+20 分**。

操作方式：在 `solution/manifest.json` 中自声明：

```json
{
  "language": "rust",
  "entrypoint": "build/solver",
  "entrypointWin": "build\\solver.exe",
  "unfamiliarLanguage": true,
  "primaryLanguages": ["Python", "Java"],
  "description": "我平时主要写 Python/Java，本次借助 AI 工具尝试用 Rust 实现"
}
```

`unfamiliarLanguage: true` 表示本次实现采用的是你 **平时不主写** 的语言。`primaryLanguages` 列出你日常主写的语言（可选，仅作记录）。**这一项基于诚信自声明，runner 不做技术验证。**

**最终成绩公式：**

```
if functionalPass == false or finalGrade == "FAIL":
    finalScore = (无)
    输出: "本次考题不通过，请继续加强练习！加油！"
else:
    baseScore = {S:100, A:90, B:80, C:70, D:60}[finalGrade]
    bonus = 20 if manifest.unfamiliarLanguage else 0
    finalScore = baseScore + bonus
```

**得分示例：**

| 场景 | 最终档位 | unfamiliarLanguage | 最终分数 |
|---|---|---|---|
| 熟悉的 Python 实现，case1=S，case2=A | A | false | 90 |
| 熟悉的 Python 实现，case1=S，case2=S | S | false | 100 |
| 不熟悉的 Rust 实现，case1=A，case2=B | B | true | 80 + 20 = **100** |
| 不熟悉的 Rust 实现，case1=S，case2=S | S | true | 100 + 20 = **120** |
| 任一 case 功能失败 | FAIL | 任意 | 「本次考题不通过，请继续加强练习！加油！」 |

### 5.4 硬超时

- Case 1：250 秒
- Case 2：1200 秒

超时立即 SIGKILL/TerminateProcess，该 case `grade=FAIL`。

## 6. 依赖与工具自由度

- **任意编程语言** 都可以提交
- **可自由引入任何商业友好 license**（MIT/BSD/Apache/MPL-2.0/PSF/HPND）的三方依赖；**不接受** GPL/AGPL
- **强烈鼓励使用 AI 编码工具**（Claude Code / Copilot / Cursor / Cline 等）完成你的实现
- **额外鼓励：** 使用 AI 编码工具时，**用你不熟悉的编程语言** 来实现这道题。这是拓展技术广度的极好机会 —— 即使你只会 Python，也可以让 AI 帮你用 Rust / Zig / Crystal / Nim / Haskell / OCaml 等不熟悉的语言实现，通过测试即可获得 **+20 分** 奖励（见 §5.3）
- 依赖安装请放在 `solution/setup.sh`（Linux/macOS）或 `solution/setup.cmd`（Windows）中；runner 在跑 case 前会执行它，安装耗时**不计入** `elapsedSeconds`
- Java 推荐使用 **JDK 21**（其它 JDK 版本 runner 不主动报错但不保证 100% 兼容）

## 7. 提交方式

在你的 solution 目录下放 `manifest.json` 声明启动方式：

```json
{
  "language": "python",
  "entrypoint": "main.py",
  "setup": "setup.sh",
  "setupWin": "setup.cmd",
  "unfamiliarLanguage": false,
  "primaryLanguages": ["Python"]
}
```

字段详细说明见 [`../docs/manifest-format.md`](../../docs/manifest-format.md)。**`unfamiliarLanguage` 与 `primaryLanguages` 为可选字段**，用于声明是否参评 +20 不熟悉语言加分（见 §5.3）。

## 8. 缓存规则

- 评测采用 **冷启动测量**：每次 runner 启动你的程序都视为首次运行
- 你的程序可以在 `--output-dir` 内写任意持久化缓存（评测后会被清理）
- **禁止跨 case 共享缓存**：写到 HOME、`inputs/` 等位置的缓存可能在下一 case 前被清理；被发现跨 case 共享缓存可能取消评分资格

## 9. 本地评测

确保已在 `inputs/case1/`、`inputs/case2/` 放好 `input.dxf` 与 `drawing.json`，然后：

**Linux / macOS：**

```bash
./scripts/run-all.sh 001-dxf-region-export ./my-solution
# 或显式选 runner（python/java/cpp/go）：
RUNNER=go ./scripts/run-all.sh 001-dxf-region-export ./my-solution
```

**Windows PowerShell：**

```powershell
.\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution
# 或：
$env:RUNNER='java'
.\scripts\run-all.ps1 -Task 001-dxf-region-export -Solution .\my-solution
```

**Windows cmd：**

```cmd
scripts\run-all.cmd 001-dxf-region-export my-solution
set RUNNER=cpp
scripts\run-all.cmd 001-dxf-region-export my-solution
```

评测完成后查看 `report.json` 里的 `summary.finalGrade`。

## 10. 样例

最小 sample-solution 见 [`sample-solution/`](sample-solution/)，包括：

- `manifest.json`：Python 入口
- `main.py`：参数解析骨架（实际是 `sys.exit(1)` 占位，需要你来实现）
- `README.md`：如何把 manifest 切换到 Java/Go/C++/任意 binary，及如何写 `setup.sh`/`setup.cmd`

## 11. 提示

- 这道题在 Python 生态有现成的优秀实现思路：`ezdxf`（DXF 解析）+ `resvg-py` 或 `matplotlib`（PNG 栅格化）。但**不限你怎么实现**。
- 性能挑战在于 case2：83 MB DXF + 140 个区域，需要避免对模型空间 重复解析，例如把整个模型空间渲染到中间缓存（Recorder + rtree），再按 bbox replay。详细优化思路可参考 `dxf2png` 项目的 `spec.md`。
- AI 编码工具能帮你从 0 到完成 70~90%。最后的 10~30%（性能调优）才是这道题真正考察的工程能力。

祝你拿到 S 档！
