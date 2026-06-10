# Case 2 — 大吞吐输出

```
case2/
├── sessions.json     # 会话脚本（1 个 bulk 会话，已存在，勿改）
├── expected.json     # 评分阈值（已存在，勿改）
├── make-payload.sh   # 生成 payload.txt（Linux/macOS）
├── make-payload.cmd  # 生成 payload.txt（Windows）
└── payload.txt       # 约 32 MB 的大文本（不入库，评测前需生成）
```

`payload.txt` 体量大且可确定性生成，因此**不提交进仓库**。评测前先生成：

**Linux / macOS：**

```bash
bash make-payload.sh
```

**Windows：**

```cmd
make-payload.cmd
```

生成的 `payload.txt` **不含任何数字**，确保会话末尾的哨兵 `1337` 只会在 `cat`/`type` 把全部内容吐完之后才出现。
