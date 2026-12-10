# 文档索引

本文档目录收纳项目的稳定结论、操作流程和验收边界。时间线日志、实验帧、
原始抓包和上游 submodule 保留在各自目录，不作为主要使用入口。

## 按任务选择

| 任务 | 文档 | 当前状态 |
|---|---|---|
| 查找/恢复 PDT 设置快照 | [PDT 注入与快照恢复](pdt.md) | 无损压缩 RAW 已真机出片；无压缩为实验项 |
| 启动和操作 QEMU | [QEMU 部署与操作](qemu.md) | FX30 6.01 官方固件可启动到原厂菜单 |
| 验证 appFw RAW 菜单补丁 | [RAW 菜单补丁](raw-menu-patch.md) | QEMU 已验证；真机出片未验证 |
| 执行 Open Gate RAM patch | [Open Gate](open-gate.md) | FX30 6.01 4K kit 支持；真机模式边界仍需单独验收 |
| 原生 RAM 菜单实验 | [RAMFX 实验](../ramfx/README.md) | QEMU getter/setter 链已验证；真机输出未验证 |
| Pilot 框架与模块移植 | [Pilot 项目](../pilot/README.md) | 框架加载和菜单链已在 QEMU 验证；真机安装未覆盖 |
| ARW 编码与解码核验 | [ARW 验证工具](../tools/arw/README.md) | 工具可用于真机样片核验 |

## 按实现路线

### 真机持久化 / 设置区

- [PDT 注入与快照恢复](pdt.md)
- [Pilot SD 卡部署与离线检查](../pilot/sd.md)

真机持久化操作前必须保留完整快照或备份；先只读/`--dry-run`，确认差异后再
执行，并在异常后停止扩展测试并恢复。

### 真机 RAM-only

- [Open Gate](open-gate.md)
- [RAMFX 实验](../ramfx/README.md)

RAM-only 不等于低风险或自动回滚。任何调用原厂 setter 的路径都可能写入
PDT/BK4、命令队列或 CP 状态；断电、进程退出和菜单消失不能替代显式恢复。

### 固件/QEMU

- [QEMU 部署与操作](qemu.md)
- [RAW 菜单补丁](raw-menu-patch.md)
- [Pilot QEMU 移植要点](../pilot/qemu-porting.md)
- [RAMFX 菜单移植笔记](../ramfx/menu-investigation.md)
- [RAMFX 验收方案](../ramfx/test-plan.md)

## 验证状态术语

文档中的状态应按层级区分：

- `stock_verified`：原厂基线可启动、可导航或行为可复现。
- `qemu_ui_verified`：菜单显示、按键边沿、getter/setter 读回或运行时状态已在 QEMU 验证。
- `runtime_state_verified`：运行时内存、通知或状态副作用已复核，不代表成片效果。
- `device_output_verified`：已由真机样片、录制或解析工具独立确认。
- `experimental`：存在观测或静态证据，但未达到稳定放行标准。

只验证菜单或内存状态不能宣称真实录制、帧率、RAW 编码、卡速或持久化已通过。
