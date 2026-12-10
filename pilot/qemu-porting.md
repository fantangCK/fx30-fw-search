# Pilot QEMU 移植要点

本文只保留在 FX30 6.01 QEMU 中复现 Pilot 加载和菜单链所需的稳定结论。它不是真机安装指南。

## 已验证链路

QEMU 中已验证：

1. 框架从固件侧加载。
2. SD 卡模块清单被读取。
3. `menu_ui` 插入原厂 `操作カスタマイズ` 页。
4. Pilot 子菜单、模块详情、模块开关界面和返回导航可用。
5. 按键按下/释放均被消费。

## 必要技术条件

1. **使用修正后的上游源码。** FX30 的菜单组、列表和详情 ID 与 a6700 不同。官方早期 release 错用 a6700 值，不能直接用于 FX30。
2. **4 KiB 页对齐链接。** 使用 `-Wl,-z,max-page-size=0x1000`。
3. **QEMU FAT 使用 8.3 短名。** 清单为 `modules.jsn`，模块文件名类似 `MENUUI.SO`。真机仍使用长名 `modules.json`。
4. **glibc 符号版本兼容。** 相机 glibc 较老，编译产物不能引用 GLIBC 2.34+ 符号。检查：

   ```bash
   objdump -T module.so | grep -o 'GLIBC_2\.[0-9]*' | sort -Vu | tail -1
   ```

5. **rootfs 不留旧模块副本。** 旧二进制可能抢先加载并掩盖 SD 卡版本。
6. **构建入口。** 使用 `pilot/modules/qemu/build-sd-modules.sh`；它复制上游工作树并施加 QEMU-only 适配，不直接修改上游源码。

## 模块边界

`pilot/modules/` 中的模块都是运行时内存补丁，不直接修改磁盘上的固件文件：

| 模块 | 作用 | 状态 |
|---|---|---|
| `raw` | 15 个产品门控字节，与 v2 三槽 RAW 菜单补丁一致 | 使用同一 memory-patch 机制；出片未验证 |
| `burst` | 7 个产品门控字节，并修正启动后已复制的 runtime support/inhibition 状态 | QEMU 用户操作链已验证；真实帧率未验证 |
| `cardspeed` | 运行时补丁 libmpr 媒体速率检查 helper | 实验模块；录制行为和真机兼容性未验证 |

`memory_patch` 会校验原字节预期值；固件不匹配时应表现为冲突日志，而不是 stray write。如果测试镜像已经静态打补丁，运行时门控字节本来就不是原厂值，不能再用字节翻转证明模块生效。

### burst 的 runtime 状态

静态 burst 补丁在 appFw 初始化前就存在；Pilot 模块是在启动过程中后应用。appFw 启动时会把产品支持记录复制进 runtime map，并计算 inhibition。只补 `.rodata` 源记录会出现菜单行可见但 ENTER 仍被拒绝。

`burst` 模块按原固件语义先撤销旧产品列贡献，补丁源门控字节并修正已复制的 runtime map 节点，再重新加回贡献。它不清空其他运行时互斥状态，也不替换原 validity callback。QEMU 中 Continuous Shooting 可 ENTER 提交，Drive Mode 父页可显示 `Cont. Shooting`；实际帧率、CMOS、成片和跨启动持久化仍未验证。

## QEMU 环境性崩溃

guest 可能在启动或长跑时触发 `mm/slab.c:2984` / `cache_alloc_refill` 并进入异常监视器。空清单、无框架或无相关模块的对照也可能出现同类问题，因此它是 QEMU/索尼内核组合下的环境性竞态，不能直接归因于 Pilot。

实用对策：

- 每次实验前完整重启 WSL。
- 单实例运行。
- 崩溃后杀掉实例重试。
- 不在 guest 内枚举 `/proc` 作为常规验证路径。
- 用串口日志、帧和宿主侧内存扫描交叉判断。

## 验证边界

QEMU 成功不代表真机兼容。真机还需要确认：

- 框架安装方式和固件版本匹配。
- SD 卡长名、目录结构和模块哈希正确。
- 菜单行为、设置持久化、实际拍摄/录制效果分别验证。
