# Case 2 — 83 MB DXF

把测试输入放进本目录：

```
case2/
├── input.dxf       # 约 83 MB 的 DXF 文件（由出题方提供）
├── drawing.json    # 与 input.dxf 配套的 bbox 定义（由出题方提供）
└── expected.json   # 评分阈值（已存在，勿改）
```

**注意：** runner 假设 `input.dxf` 和 `drawing.json` 都存在，否则会以 `RUNNER_INTERNAL_ERROR` 失败。
