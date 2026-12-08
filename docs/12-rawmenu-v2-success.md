# RAW 文件类型菜单补丁 v2 —— QEMU 验证成功

**日期**：2026-12-08 · **运行**：`menu-runs/rawv2233953` · **判定**：✅ 通过（含端到端选中）

## 结论

5 字节 v1 补丁（仅 0x387 槽）无效后，v2 扩展至三槽（0x387/0x38d/0x393）共 15 字节，
在 QEMU 中完整验证：

1. **菜单行出现**：`画質/画像サイズ設定` 子菜单在文件格式=RAW 时显示 `RAW記録方式` 行
   （[证据](evidence/rawmenu-row-appeared.png)）
2. **三选项齐全**：`非圧縮 / ロスレス圧縮 / 圧縮` 全部可见无灰显
   （[证据](evidence/rawmenu-picker-3options.png)）
3. **无损压缩可选中**：选择 `ロスレス圧縮` 后重开选择器确认为当前值，
   runtime validity 回调不拦截（[证据](evidence/rawmenu-lossless-selected.png)）

## v1 阴性原因分析（为什么必须三槽）

反汇编三个父显示回调（objdump, pristine appFw）：

```
0x387 父 (0x1DE42D0): cmp w0,#3 + cset ne → 运行时状态≠3 才显示
0x393 父 (0x1DE4310): cmp w0,#3 + cset eq → 运行时状态=3 才显示
0x38d 父 (0x1E339CC): b 1de4310          → 与 0x393 共享同一回调(状态=3 组)
```

三槽是互斥状态机切换而非冗余——Sony 按 BSS 状态变量（u32 @VA `0x832096C`）
二选一挂载。v1 只补 0x387，若运行时状态=3 则永不显示。v2 全补保证任一分支有且仅有一个可见。

## v2 补丁字节清单（15 字节，全部 00→01 等长翻转）

每槽 5 字节：全参数支持 + 父项产品列 + 3 叶行产品列（非压缩/无损/压缩）：

| 槽 | 支持字节 | 父项可见性 | uncompressed | lossless | compressed |
|---|---|---|---|---|---|
| 0x387 | 0x37e0894 | 0x43f687a | 0x43db05a | 0x43db0f2 | 0x43db352 |
| 0x38d | 0x37e089c | 0x43f72d2 | 0x43e442a | 0x43e44c2 | 0x43e4722 |
| 0x393 | 0x37e08a4 | 0x43f7372 | 0x43e4852 | 0x43e48ea | 0x43e4b4a |

负对照保持不动：L/M/S 分辨率变体 ×3 槽 + compressed 重复行 ×3 槽（共 12 行）。
补丁器：`qemu/kit/overlay/tools/patch-appfw-rawmenu.py`（全部结构校验+RELA 重叠检查）。

合并哈希（burst+v2 链式）：appFw sha256 前缀 `25f514bbc3aa55c8`。

## 操作序列（bootseq 15 键，用户设计）

```
ENTER,MENU,LEFT,DOWN,RIGHT,DOWN,ENTER,ENTER,UP,UP,ENTER,DOWN,DOWN,DOWN,ENTER
```

关键路径：取消首设 → 菜单 → 撮影>画質/記録 → 画質/画像サイズ設定 →
文件格式 RAW+JPEG→RAW（UP,UP,ENTER）→ 此时 RAW記録方式行出现。

**前置条件**：文件格式必须含 RAW（否则行动态隐藏——这是 additional_display_callback_condition
在 FX30 合并菜单中的表现），且静态影像模式（桥接已自动处理）。

## 边界与未尽事项（诚实清单）

- **capture_verified 仍为 false**：菜单链/取值链验证完毕，但 QEMU 无 CMOS 不能真拍，
  RAW 实际编码（无损压缩出片）只能真机验收
- 14bit 问题：菜单层不暴露位深；无损压缩恒 14bit 属管线行为，真机验证时一并确认
- 选中值持久化未验：Backup_save=0，重启即失（持久化链路在未完成事项）
- 真机部署前必须清 WBI（见上游警告）
