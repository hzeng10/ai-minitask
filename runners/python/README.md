# Python Runner

零三方依赖，仅 Python 3.10+ 标准库。完整 spec 见 [`../../docs/runner-design.md`](../../docs/runner-design.md)。

## 运行

**Linux / macOS：**

```bash
python3 runners/python/runner.py \
    --solution ./my-solution \
    --task 001-dxf-region-export \
    --report ./report.json
```

**Windows PowerShell：**

```powershell
python runners\python\runner.py `
    --solution .\my-solution `
    --task 001-dxf-region-export `
    --report .\report.json
```

**Windows cmd：**

```cmd
python runners\python\runner.py --solution my-solution --task 001-dxf-region-export --report report.json
```

## 关键参数

| 参数 | 说明 |
|---|---|
| `--solution PATH` | 必填。考生 solution 目录（含 manifest.json） |
| `--cases DIR` | 可选。case 根目录，默认 `<repo>/tasks/<task>/inputs` |
| `--task ID` | 可选。任务 ID，默认 `001-dxf-region-export` |
| `--case NAME` | 可选。只跑某个 case（可重复，例如 `--case case1`） |
| `--report PATH` | 可选。报告输出路径，默认 `./report.json` |
| `--work-dir DIR` | 可选。考生输出目录的根（默认系统 tmp，跑完即删） |
| `--keep-output` | 可选。保留考生产出 |
| `--verbose` | 可选。打印 spawn 命令与子进程 tail |

## 输出

跑完后 stdout 一行总结，详细 JSON 报告在 `--report` 路径。FAIL 时打印「本次考题不通过，请继续加强练习！加油！」，否则打印最终分数（含 +20 加分如适用）。

## 已知局限

- Windows 上 `TerminateProcess` 不递归 kill 子进程的子进程。考生程序应避免长时间 detached subprocess。
- Setup 脚本最长 600s 超时，独立于 case hardTimeoutSec。
- Runner 不解释 PNG 内容，只校验文件头 + 尺寸。
