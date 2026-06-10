# 评分客户端 (driver) — 请勿修改

> ⚠️ 本目录是 **题目自带的评分客户端**，不是考生需要实现的部分，也不应被考生修改或复制。

`driver.py` 是评测时由考生提交的包装脚本（`run.sh` / `run.cmd`）在**启动考生服务之后**调用的客户端。它负责把考生的常驻服务驱动成一次可被 runner 校验的批处理产出。

## 它做什么

1. 读 `--sessions <sessions.json>`；
2. 对每个 session：用标准库手写的 WebSocket 客户端连到考生服务 `ws://<host>:<port>/`（一个连接 = 一个会话）；
3. 按 `steps` 回放：`input` / `resize` / `expect`(读到 pattern 否则超时判失败) / `expectExit`(等连接关闭) / `wait`；
4. 把服务回送的每条 `{"type":"output","data":...}` 录成 asciinema v2 `.cast`（每会话一个文件，写到 `--output-dir` 下**唯一一个时间戳子目录**）；
5. 汇总 `output.json`：`metadata.{totalSessions,succeeded,failed,elapsedSeconds}` + `sessions[].{id,castPath,cols,rows,exitCode,ok}`。

## 退出码约定

driver 只要**完成运行并写出 `output.json`** 就退出 `0`；单个会话的成功/失败体现在计数器里（由 validator 的 `countersMatch` 判定 `succeeded==N && failed==0`）。仅当 driver 自身用法/内部错误时才非零退出。

## 设计要点

- **零三方依赖**：WebSocket 握手 + 帧编解码全部基于 Python 标准库，任何带 `python3` 的机器（含 Windows）都能跑，无需 `pip install`。
- **录制上限**：单会话最多录 `CAST_RECORD_CAP`(256 KB) 输出到 `.cast`，超出仍继续排空（用于哨兵匹配）但不再落盘——避免 driver 自身成为大吞吐用例的瓶颈，使耗时主要反映**考生服务**的吞吐。
- **expect 抗竞态**：接收线程维护有界滚动缓冲，`expect` 命中先于其武装到达的输出也算数。

## 调用示例（调试用）

```bash
python3 driver.py --sessions ../inputs/case1/sessions.json \
                  --output-dir /tmp/c1 --port 3001
```
