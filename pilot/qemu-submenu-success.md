# Pilot 子菜单 QEMU 验证成功（2026-12-10）

**结论：Pilot 菜单系统在 FX30 6.01 固件 QEMU 全系统模拟中完整打通。**
从 SD 卡动态加载到菜单插入、子菜单、模块详情、返回导航，全链路验证通过。

## 验证证据链（retry8 实例，帧证据在 pilot/qemu-frames/retry8/）

| 步骤 | 帧 | 证据 |
|---|---|---|
| 启动向导 | frame-000~003 | 语言选择→Creators' App→拍摄主界面，全部正常 |
| 菜单插入 | frame-005-boot-up | **Setup > Operation Customize 页出现 "Pilot" 行**（44/56 页末位） |
| 子菜单打开 | frame-006-boot-enter | **标题 Setup > Operation Cus... > Pilot**，列出 Pilot Version / menu_ui 两行 |
| 模块配置页 | frame-008-boot-enter | menu_ui 下钻出 **Language / Module Info & Switch** |
| 模块详情页 | frame-010-enter | **Status: Enabled / Path: A:/pilot/pilot_menu_ui.so / Module Switch: [_ON] / OK** 全要素渲染 |
| 返回导航 | frame-011-enter | OK 键正确返回 menu_ui 列表页 |
| 按键消费 | retry8-nav.log | 全部 8 键按下+松开 rc 0——**冻结彻底消失** |

## 成功的技术条件（缺一不可）

1. **上游修复源码**（commit 2367479）：FX30 正确偏移 group `0x4B7` / list `0x277` / detail `0x1A8`。
   官方 release fx30-v0.1.0-pre.1 错用 a6700 值（0x535/0x293/0x1C3），**不可用**——必须自行编译。
2. **4 KiB 页对齐链接**：`-Wl,-z,max-page-size=0x1000`，否则 QEMU 动态链接器无法正确映射。
3. **8.3 短名**：QEMU FAT 后端只读短名，清单必须为 `modules.jsn`、模块 `MENUUI.SO`（仅 QEMU；真机用长名）。不仅框架 loader，menu_ui 自己的 `read_modules_json_fsys()` 也必须在 QEMU 构建副本中改读 `modules.jsn`；否则它读清单失败并退化成合成的一行 `pilot_menu_ui.so`。
4. **glibc 兼容垫片**：`__isoc23_sscanf/strtoull` 转发（WSL gcc-13 新头文件 vs 相机 glibc 2.25）。
5. **rootfs 无残留副本**：`/pilot/modules/` 必须为空，否则旧二进制抢先加载（血泪教训）。
6. 构建入口：`pilot/qemu/build-sd-modules.sh`（上游工作树零修改）。

## 与功能代码的关系

功能代码与上游官方**零差异**——所有改动均为 QEMU 环境适配层（构建补丁），
真机部署不需要其中任何一项。详见前文会话核对或 build-sd-modules.sh 注释。

## 残留问题：QEMU 环境性崩溃（与 Pilot 无关）

guest 内核 `mm/slab.c:2984`（cache_alloc_refill）崩溃**双峰分布**：
- ~700s guest 窗口：多数启动在此死亡（竞态失败）
- ~9000s：幸存者深度运行后仍迟早中招

归因矩阵证明与 pilot 组件边际相关但非因果（空清单/无框架对照组也会崩），
本质是索尼内核在 QEMU TCG 下的内存分配竞态。**对策=自动重试装置**（pilot-retry.py）：
崩溃即杀即重启，幸存者立即自动执行 bootseq 全序列。本次成功即第 8 次尝试产物。
真机不受此问题影响——这是纯模拟器 artifact。

## 操作序列（复现用）

bootseq（`/root/pilot-build/fx30-sd.AY1XIb/manual-only`）：
`UP,ENTER,DELETE,MENU,UP,ENTER` —— 语言→相机设置→菜单→UP 落到 Pilot 行→进入。
菜单落点依赖记忆位置稳定（两次独立启动均落在 Dial Customize 45/56）。
