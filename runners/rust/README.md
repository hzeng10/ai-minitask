# Rust Runner

零三方依赖（仅 `std`），Rust 1.70+。完整 spec 见 [`../../docs/runner-design.md`](../../docs/runner-design.md)。

## 构建

**Linux / macOS：**

```bash
cd runners/rust
cargo build --release
# 二进制：target/release/runner
```

**Windows PowerShell：**

```powershell
cd runners\rust
cargo build --release
# 二进制：target\release\runner.exe
```

如果未安装 Rust，先 `winget install Rustlang.Rustup` 或访问 https://rustup.rs/。

## 运行

```bash
./target/release/runner --solution ./my-solution --task 001-dxf-region-export --report ./report.json
```

或在仓库根目录用脚本：

```bash
RUNNER=rust ./scripts/run-all.sh 001-dxf-region-export ./my-solution
```

## 关键参数

| 参数 | 说明 |
|---|---|
| `--solution PATH` | 必填。考生 solution 目录（含 manifest.json） |
| `--cases DIR` | 可选。case 根目录，默认 `<repo>/tasks/<task>/inputs` |
| `--task ID` | 可选。任务 ID，默认 `001-dxf-region-export` |
| `--case NAME` | 可选。只跑某个 case（可重复） |
| `--report PATH` | 可选。报告输出路径，默认 `./report.json` |
| `--work-dir DIR` | 可选。考生输出目录的根（默认系统 tmp，跑完即删） |
| `--keep-output` | 可选。保留考生产出 |
| `--verbose` / `-v` | 可选。打印 spawn 命令与子进程 tail |

## 已知局限

- Windows 上 `Child::kill()` 不递归 kill 子进程的子进程
- Setup 脚本最长 600s 超时（与 Python runner 一致）
- 子进程退出码超过 `i32::MAX` 时被截断（实际场景几乎不会触发）

## 等价性

本 runner 与 Python/Go/Java/C++ runner 的输出（除易变字段外）应当 byte-identical。如有偏差，以 Python runner 为金标准修复。
