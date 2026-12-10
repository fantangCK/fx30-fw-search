# RAW 菜单补丁

本文记录 FX30 6.01 `appFw.so` RAW 文件类型菜单 v2 补丁的稳定结论。补丁已在 QEMU 中验证菜单显示和选中链；**不代表真机出片验证**。

## 结论

v2 补丁对三个互斥槽位 `0x387` / `0x38d` / `0x393` 共翻转 15 个字节，全部 `00 → 01`、等长、不改布局。QEMU 验证结果：

- `画質/画像サイズ設定` 在文件格式含 RAW 时显示 `RAW記録方式` 行。
- 选择器包含 `非圧縮 / ロスレス圧縮 / 圧縮` 三项。
- `ロスレス圧縮` 可选中，重开选择器后保持。

证据图：

- [菜单行出现](evidence/rawmenu-row-appeared.png)
- [三个选项](evidence/rawmenu-picker-3options.png)
- [无损压缩选中](evidence/rawmenu-lossless-selected.png)

## 为什么必须补三槽

RAW File Type 在固件中有三份槽位参数。父项显示回调按运行时状态互斥挂载：

```text
0x387：状态 != 3 时显示
0x38d：与 0x393 同组，状态 == 3 时显示
0x393：状态 == 3 时显示
```

v1 只补 `0x387`，运行时命中另一组时菜单仍不可见。v2 同时补三槽，保证任一分支有且仅有一组可见。

## 补丁字节

每槽 5 字节：全参数支持、父项产品列、非压缩/无损压缩/压缩三行产品列。

| 槽 | 全参数支持 | 父项可见性 | uncompressed | lossless | compressed |
|---|---|---|---|---|---|
| `0x387` | `0x37e0894` | `0x43f687a` | `0x43db05a` | `0x43db0f2` | `0x43db352` |
| `0x38d` | `0x37e089c` | `0x43f72d2` | `0x43e442a` | `0x43e44c2` | `0x43e4722` |
| `0x393` | `0x37e08a4` | `0x43f7372` | `0x43e4852` | `0x43e48ea` | `0x43e4b4a` |

表中为静态文件坐标。菜单记录所在 RW 段的运行时 VA 通常是文件偏移 `+0x10000`；补丁器会通过 ELF program header 计算，不要求手工换算。

刻意不改：

- Lossless L/M/S 分辨率变体行。
- product-6 的重复 compressed 行。
- 全部显示、getter/setter、validity 回调。
- 资源和布局数据。

## 补丁器

维护副本：

- `qemu/kit/overlay/tools/patch-appfw-rawmenu.py`
- `tools/patch_appfw_rawmenu.py`（同一 v2 离线副本）

补丁器执行这些检查：

1. 输入 `appFw.so` 大小和 SHA-256 身份校验。
2. 每个父项/叶行的 ID、参数、回调地址结构校验。
3. RELA 重定位重叠检查，避免补丁字节被加载时覆盖。
4. 负对照行保持隐藏。
5. 输出后读回比对，不写回原输入文件。

手工构建示例：

```bash
python tools/patch_appfw_rawmenu.py \
  --input appFw.so \
  --output appFw.rawmenu.so \
  --manifest rawmenu-audit.json
```

在 QEMU staging 中通常不直接运行补丁器，而是：

```bash
FX30_RAW_MENU=1 python3 tools/stage-ui.py
```

可与连拍补丁链式组合；两者字节不重叠：

```bash
FX30_APPFW_BURST=1 FX30_RAW_MENU=1 python3 tools/stage-ui.py
```

## QEMU 验证路径

```text
取消首设对话框
→ MENU（触发静态影像模式桥）
→ 撮影 > 画質/記録
→ 画質/画像サイズ設定
→ 文件格式切到 RAW
→ RAW記録方式
→ 选择 ロスレス圧縮
```

文件格式必须先含 RAW；否则该行会被原厂动态显示条件隐藏。这不是补丁缺陷。

## 边界

- QEMU 没有 CMOS，不能验证实际 RAW 编码。`capture_verified=false`。
- 菜单补丁和 PDT 无损压缩注入是两条路线。真机 PDT 无损压缩不依赖该菜单补丁。
- 菜单设置当前不保证跨重启持久化。
- 真机固件部署属于高风险路线；必须保留原件、使用明确恢复链路，并在刷入后清理 WBI，否则相机可能从旧 Warm Boot Image 恢复。
- 仓库不开放相机端固件部署步骤。
