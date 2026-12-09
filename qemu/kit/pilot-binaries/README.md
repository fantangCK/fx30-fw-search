# pilot-binaries — FX30 pilot 框架+模块补丁存档

原始文件来源：官方 release `fx30-v0.1.0-pre.1`（giggity-flip/Pilot-fx30）
- pilot_fx30.so sha256 9785c8de... = 官方一致
- 用户 2026-12-09 提供，与 release 字节一致

## 补丁清单

### pilot_fx30.so（框架，已补丁版）
基于 orig 的两处修改：
1. 字符串 `modules.json` → `modules.jsn`（等长覆盖 `json`→`jsn\0`）
   原因：QEMU file-media 后端不支持 4 字符扩展名（8.3 限制）
2. @0x65c8 `cbz x0` (802e00b4) → `nop` (1f2003d5)
   原因：模块缺 pilot_module_model_fx30 动态符号，dlsym 失败即 skip
   （pre-release 构建问题；vaddr==file offset）

### pilot_menu_ui_fx30.so（模块，已补丁版）
1. @0x9ada `modules.json` → `modules.jsn`
2. @0x9b59 `config.json` → `config.jsn`

## 部署位置（QEMU）
- 框架 → menu-root/usr/lib/pilot_fx30.so（rootfs，岛代码 dlopen）
- 模块 → ui-card.fat 内 /PILOT/MENUUI.SO（8.3短名！）
- MODULES.JSN 内容必须是数组格式：{"modules":["menuui.so"]}

## 重建卡镜像
mkcard.sh（WSL内运行）：FAT32 128MB，模块文件首拷（连续分配）

## 验证状态（2026-12-09）
全链验证通过：staging→dlopen→init→gid 0x277 注册进运行时结构（内存实锤）
详见 docs/evidence/wildmenu/FINDINGS.md round11

## FX30 menu-rendering fixes（2026-12-09 深夜，QEMU 画面确认）

`pilot_menu_ui_fx30_slot100_vistpl.so` 是当前可用版本：

- sha256 `f6aac5bc19417a4f915accd83e0b991e3454bd03b40ec3fd66508a100b4c17fa`
- 基线：`pilot_menu_ui_fx30.so`（官方 FX30 pre-release + 8.3 文件名补丁）

两处追加二进制修复：

1. **插入菜单组修正（slot100）**
   - 原逻辑把 Pilot 插进 FX30 menu-table slot102 / group `0x31`（触摸操作），
     因此 44/56「操作カスタマイズ」永远看不到。
   - 改为 slot100 / group `0x2f`（操作カスタマイズ）：
     - row-count 偏移 `#1584` → `#592`
     - stock count 校验 `10→11` 改为 `12→13`
     - empty-row 写入偏移 `#18216/#18224/#18232` → `#17272/#17280/#17288`
   - live memory 曾确认 clone table `group=0x2f,count=13,row12=[0x535,0,desc]`。

2. **可见行模板修正（vistpl）**
   - 原 parent non-setting descriptor 模板 `0x43a8180` 只在空 slot85/group `0x1dd`
     被引用，不是操作自定义里的可见行；拷贝它会带上不适配的布局/状态字段。
   - 改为 `0x43c1ef0`：slot100 row1 / row id `0x27a` 的原生可见
     Custom Key 分支行模板。
   - 二进制位置：`0x86ac/0x86b0` 的 immediate 从 `0x43a8180` 改为 `0x43c1ef0`。

验证：QEMU `vtpl3222233`，bootseq `ENTER,DELETE,MENU,UP`，44/56
「操作カスタマイズ」第三行出现红色高亮 `Pilot`。证据：
`docs/evidence/wildmenu/pilot-menu-visible-vtpl3222233.png`。

真机 SD 卡的格式、文件命名和验证边界见 [Pilot SD 卡指南](../../../docs/17-pilot-sd.md)。
