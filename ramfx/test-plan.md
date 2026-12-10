# FX30 RAMFX 验收方案

范围：FX30 6.01 QEMU 中的独立 RAMFX 原生菜单、RAW 主槽和 Burst 设置链。QEMU 只验证导航、按键、getter/setter 读回和副作用；真机出片、连拍帧率和持久化必须单独验收。

## 1. 固定基线

- 固定 QEMU 构建、原厂 `appFw.so` / `cpapp-b.bin` SHA-256、内核、DTB、命令行、测试卡内容、preload 和环境变量。
- 每轮使用独立 initrd 和测试卡副本，保留原件；记录实际装载内容，不只记录脚本参数。
- 每个新实验完整重启 WSL、单实例运行。保存 `console.log`、`navdriver.log`、关键帧及哈希、`imlog` 和主机时间线。
- 一次只改一个变量。可疑差异做 A/B/A 复验；候选配置至少三次独立冷启动。
- 不把 guest `/proc` 扫描放在正常路径。出现异常监视器、按键未消费或超时即停止重放并保留现场。

## 2. 启动和原厂对照

启动通过必须同时满足：

- shell 发出的唯一 nonce 命令返回完成标记。
- 帧不是 QEMU 占位图。
- 输入桥消费按下和释放两个边沿。
- 能打开、关闭并重开原厂菜单。

`FX30_GUEST_READY`、`FX30_SESSION_APP_STARTED`、`NAVLOOP_START` 和 QEMU PID 都不单独算通过。

原厂对照用于区分环境崩溃和菜单问题。`mm/slab.c:2984` 已在无 RAMFX 的对照中出现；同类失败不能直接记为 RAMFX 失败，但也不能把幸存运行当成稳定性证明。

## 3. 原生菜单验收

`--native-menu` 至少需要验证：

1. RAMFX 入口只出现一次，且在 `44/56 操作カスタマイズ` 中可见。
2. ENTER 进入正确子页；行数、颜色、帮助和底部按键提示符合 `0x276` 普通列表。
3. 上下键移动，`*` 正确表示进入时的当前值。
4. MENU、LEFT 和 `Back` 行只返回，不调用 setter。
5. 返回后父页焦点正确；重复进出至少十次，相邻原厂条目行为不变。
6. 三次独立冷启动复验。

只有入口可见但工厂未返回、返回不写日志或帧无变化，均判失败。

## 4. 功能项验收

| 功能 | QEMU 验收 | 仍需真机验证 |
|---|---|---|
| RAW | Lossless/Compressed/Uncompressed 逐项 ENTER；检查静态照片模式和主槽上下文；getter 读回等于请求值；取消不写 | ARW 编码、位深、可解码性、文件体积和跨重启状态 |
| Burst | Hi+/Hi/Mid/Lo 与 Single 逐项验证；Drive 只在 Single/Continuous 间切换；读回不一致时恢复先前值 | 实际帧率、缓冲、写卡影响、`0x1100` 联动和跨重启状态 |
| Creative Look | 未启用；先只读确认活动 CP 记录和刷新点 | 固定曝光/白平衡/光源下的色卡对比 |

当前缺口：Mid 尚未完成无崩溃提交复验；`0x1100` 联动未动态确认。

## 5. 持久化和回滚

RAMFX 菜单和 hook 是 RAM-only，但 RAW/Burst 功能项调用原厂 setter，设置本身可能按原厂路径持久化。验收时必须：

- 记录进入前 getter 值。
- 测试后改回进入前的值并读回确认。
- 检查是否发生非预期的固件、PDT/BK4 或 SD 配置写入。
- 不把“进程重启后 RAMFX 消失”当作设置已经恢复。

## 6. 放行标准

明确区分：

- `boot_verified`
- `native_menu_verified`
- `runtime_state_verified`
- `device_output_verified`

前三项可由 QEMU 证据支持；`device_output_verified` 必须来自真机样片/录制和独立解析工具。没有稳定 UI 基线时不做功能验收；无法证明安全回滚的功能不得标记为可用。
