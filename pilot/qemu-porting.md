# Pilot QEMU 移植要点

本文只保留在 FX30 6.01 QEMU 中复现 Pilot 加载和菜单链所需的稳定结论。它不记录逐轮实验过程，也不构成真机安装指南。

## 已验证链路

QEMU 中已验证：

1. 框架从固件侧加载。
2. SD 卡模块清单被读取。
3. `menu_ui` 插入原厂 `操作カスタマイズ` 页。
4. Pilot 子菜单、模块详情、模块开关界面和返回导航可用。
5. 按键按下/释放均被消费。

## 必要技术条件

以下条件缺一不可：

1. **使用修正后的上游源码。** FX30 的菜单组、列表和详情 ID 与 a6700 不同。官方早期 release 错用 a6700 值，不能直接用于 FX30 QEMU 验证。
2. **4 KiB 页对齐链接。** 使用 `-Wl,-z,max-page-size=0x1000`，否则 QEMU 动态链接器可能无法正确映射模块。
3. **QEMU FAT 使用 8.3 短名。** 清单为 `modules.jsn`，模块文件名类似 `MENUUI.SO`。这只是 QEMU 文件媒体后端限制；真机仍使用长名 `modules.json`。
4. **glibc 符号版本兼容。** 相机 glibc 较老，编译产物不能引用 GLIBC 2.34+ 的符号。检查：

   ```bash
   objdump -T module.so | grep -o 'GLIBC_2\.[0-9]*' | sort -Vu | tail -1
   ```

   结果不应高于相机可接受版本；必要时使用兼容垫片或 `.symver`。
5. **rootfs 不留旧模块副本。** `menu-root/pilot/modules/` 或等价位置若存在旧二进制，可能抢先加载并掩盖 SD 卡版本。
6. **构建入口。** 使用 `pilot/qemu/build-sd-modules.sh`，它会复制上游工作树并施加 QEMU-only 适配，不直接修改上游源码。

## RAW / burst 模块

`pilot/modules/raw/`、`pilot/modules/burst/` 和 `pilot/modules/cardspeed/` 是独立的运行时内存补丁模块：

- `burst`：7 个产品门控字节，并额外处理后补丁时机造成的 runtime support/inhibition 状态。
- `raw`：15 个产品门控字节，与 QEMU 验证过的 v2 三槽 RAW 菜单补丁一致。
- `cardspeed`：实验性 libmpr 媒体速率 helper 补丁；只绕过速率足够性判断，尚未做录制验证。
- 两者通过框架的 `memory_patch` API 写已加载的 `appFw.so` 内存，不改固件文件。
- `memory_patch` 会校验原字节仍是 `00`；固件不匹配时应表现为冲突日志，而不是 stray write。
- 如果测试镜像已经静态打补丁，运行时门控字节本来就是 `01`，无法再用字节翻转证明模块生效；这不等于模块失败。

### burst 的后补丁禁止态问题（2026-12-10 已验证）

静态 burst-v7 补丁在 appFw 初始化前就存在；Pilot 模块则是在启动过程中后应用。两者有一个关键差别：appFw 启动时会把产品支持记录复制进 runtime map，并由原产品适配引擎把“不支持”转换成带引用计数的 inhibition 状态。只补 `.rodata` 源记录会出现：

- Drive Mode 和 Hi+/Hi/Mid/Lo 行可以显示；
- ENTER 仍弹 `This function is currently disabled.`；
- 根因不是菜单行缺失，而是 runtime map 副本和已计算的 inhibition 仍旧。

`pilot/modules/burst/pilot_burst.c` 现在按原固件语义处理：

1. 若产品适配已运行，先调用原适配函数撤销旧产品列贡献；
2. 补丁源门控字节，同时遍历原 unordered-map 并修正已复制节点：
   - `0x666` 整参数支持节点；
   - `0x421` / value=1 的逐值支持节点；
3. 再调用原适配函数按补丁后的支持表重新加回；
4. 不清 `0x831ebe6`、`0x8321720..0x8321724`，也不替换原 validity callback，因此其它真实运行时互斥仍保留。

QEMU 用户操作验证通过：Continuous Shooting 可 ENTER 提交，Drive Mode 父页显示 `Cont. Shooting`；速度行可从 Hi+ 调到 Hi 并再次 ENTER 提交，不再出现禁用框。关键帧在 `pilot/qemu-frames/burst-reeval/`。本次验证的二进制哈希为 `ad62fa8c045bf166718588728ba6e00e097c4488a7defc0d19441cc00b5d0fc7`（11168 B）。实际帧率、CMOS、成片和跨启动持久化仍未验证。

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
