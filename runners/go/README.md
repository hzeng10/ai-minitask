# Go Runner

零三方依赖，Go 1.21+。完整 spec 见 [`../../docs/runner-design.md`](../../docs/runner-design.md)。

## 构建

**Linux / macOS：**

```bash
cd runners/go
go build -o runner ./...
# 二进制：runners/go/runner
```

**Windows PowerShell：**

```powershell
cd runners\go
go build -o runner.exe .\...
# 二进制：runners\go\runner.exe
```

如果未安装 Go，先 `winget install GoLang.Go` 或访问 https://go.dev/dl/。

## 运行

```bash
./runner --solution ./my-solution --task 001-dxf-region-export --report ./report.json
```

或在仓库根目录用脚本：

```bash
RUNNER=go ./scripts/run-all.sh 001-dxf-region-export ./my-solution
```

## 关键参数

| 参数 | 说明 |
|---|---|
| `--solution PATH` | 必填。考生 solution 目录（含 manifest.json） |
| `--cases DIR` | 可选。case 根目录 |
| `--task ID` | 可选。任务 ID，默认 `001-dxf-region-export` |
| `--case NAME` | 可选。只跑某个 case（可重复） |
| `--report PATH` | 可选。报告输出路径，默认 `./report.json` |
| `--work-dir DIR` | 可选。考生输出目录的根 |
| `--keep-output` | 可选。保留考生产出 |
| `--verbose` | 可选。打印 spawn 命令与子进程 tail |

## 已知局限

- Windows 上 `cmd.Process.Kill()` 不递归 kill 子进程的子进程
- Setup 脚本最长 600s 超时
