# dxf2png-wrapper（内部回测专用）

**⚠ 仅供 runner 自测使用，不对外公开给考生。**

这是一个 shim solution，把 [`dxf2png`](https://github.com/) 项目当作"考生提交"喂给 runner。用于：

1. 跑通新写的 runner 是否符合规范；
2. 4 个 runner 等价性回测；
3. 给评分阈值校准（确认 dxf2png 在标准硬件下能拿到 S/A 档）。

## 前置条件

- `/home/z00841170/dev/dxf2png/` 已经安装好（含 `.venv/`）。或者用环境变量 `DXF2PNG_VENV` 指向别处。

## 用法

Linux/macOS：

```bash
./scripts/run-all.sh 001-dxf-region-export tasks/001-dxf-region-export/reference-solutions/dxf2png-wrapper
```

Windows：

```cmd
scripts\run-all.cmd 001-dxf-region-export tasks\001-dxf-region-export\reference-solutions\dxf2png-wrapper
```

## 验证 4 runner 等价性

```bash
for r in python go java cpp; do
  RUNNER=$r ./scripts/run-all.sh 001-dxf-region-export \
      tasks/001-dxf-region-export/reference-solutions/dxf2png-wrapper \
      --report /tmp/ref-$r.json
done

# 期望：4 份 report.json 在 mask 掉易变字段后 byte-identical
./scripts/check-runners-equiv.sh /tmp/ref-{python,go,java,cpp}.json
```
