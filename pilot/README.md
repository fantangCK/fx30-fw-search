# pilot/ —— FX30 6.01 Pilot 移植工程

将 [Himpq/Pilot](https://github.com/Himpq/Pilot)（`reference/pilot/` 有克隆）移植到
ILME-FX30 6.01，实现**免刷固件、拔卡可逆**的菜单解锁与功能模块。

**核心目标：新增自定义菜单**（不止解锁已有项）——机制分析见 docs/new-menu-analysis.md。

## 目录

```
pilot/
  README.md               本文件
  analyze-fx30.py         ★ 自动化分析: 从 FX30 appFw.so 提取移植所需的全部偏移
                          (DT_INIT/尾声hook点/PT_LOAD余量/dlopen/dlsym PLT/岛空间)
  targets/fx30/patch.json 移植描述文件(模板, 待分析结果填充)
  modules/rawmenu/        RAW+连拍菜单解锁模块骨架(15+字节内存补丁表已内置)
  docs/                   移植笔记
```

## 移植路线（PORTING.md 四件套的 FX30 实例）

| 步骤 | 状态 | 产物 |
|---|---|---|
| 1. AP hook 点定位 | 🔨 analyze-fx30.py 自动提取 | patch.json 的 va/offset 字段 |
| 2. 岛代码适配 | 📋 A6700 island 可近乎照抄 | patch.json target_bytes |
| 3. pilot.so FX30 构建 | ⬜ 需 sdk 头文件 | pilot_target_fx30_fw601.h |
| 4. rawmenu 模块 | 🔨 骨架已建,补丁表已内置 | modules/rawmenu/ |
| 5. **menu_ui 移植(新增菜单核心)** | 📋 机制已解析,见 docs/new-menu-analysis.md | P2 硬仗 |
| 6. 自主菜单项 | 📋 P2 之后近免费(模块注册机制) | RAW直选/连拍快捷档 |
| 5. QEMU 验证 | ⬜ 虚拟 SD 注入 | 帧证据链复用 |
| 6. 真机 preflight | ⬜ | tools/pilot.py flash prepare-ap |

## 关键设计决策

- **hook 机制**（照 A6700）：appFw.so DT_INIT 尾声 `ldp x29,x30,[sp],#0x10`
  改写为 `b <island>`；岛代码 dlopen `/usr/lib/pilot.so` 后原样恢复执行。
  岛放 PT_LOAD[0] 末尾扩展区（program header p_filesz/p_memsz 同步扩大）
- **模块补丁目标**（已验证）：RAW 菜单 15 字节（地址见模块源码注释，
  即 qemu/workspace/patch-appfw-rawmenu-v2.py 同批地址）+ 连拍补丁字节
- **运行时内存补丁**：模块加载时把这些字节在 im.elf 进程内存里 0→1 翻转，
  与固件刷写效果等价但拔卡可逆
- **QEMU 先行**：FX30 QEMU 的 rootfs 可随意植入 pilot.so，虚拟 SD
  （file backend 已验证被固件消费）放模块，全部链路模拟器先验证

## 防变砖纪律

1. 一切先在 QEMU 验证——真机只做"已验证操作的回放"
2. 真机首次必须 `prepare-ap` 只读预检通过才允许写入
3. pre-install 备份不离机
