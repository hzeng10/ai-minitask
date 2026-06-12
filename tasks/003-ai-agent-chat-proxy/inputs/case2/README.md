# inputs/case2 — 大流式吞吐

单会话 `big-stream`：claudecode 上游按 `@big:32` 流式吐出约 **32 MB** digit-free 文本 delta，哨兵 `SENTINEL-1337` **仅在全部输出排空后**出现。评分客户端断言收到哨兵——这要求你的服务把整条流真正转完。

考点：**流式吞吐 / 输出背压不死锁**。朴素实现（先把上游读完再回、或写客户端阻塞时停读上游）很容易在这里降档甚至卡死。

- 32 MB 大流由上游 mock **现场生成**，仓库里**无需准备任何大文件**。
- `expected.json`：`payloadSizeMB=32`、评分阈值、硬超时（**不要修改**）。`expectedConversationCount=null` → runner 自动推导（=1）。
- 阈值为占位值，正式发布前需用参考服务在目标机实测标定。
