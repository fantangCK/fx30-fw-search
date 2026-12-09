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
