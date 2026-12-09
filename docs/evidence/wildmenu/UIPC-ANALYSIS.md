# FX30 Pilot / UIPC / 设置写入死锁静态分析

日期：2026-12-09
性质：纯只读静态分析。未启动、停止、重启或修改任何 QEMU 运行状态。
分析对象：

- `reference/pilot-fx30/`（本地镜像，remote 为 `giggity-flip/Pilot-fx30`）
- `qemu/kit/pilot-binaries/pilot_fx30.so` / `pilot_menu_ui_fx30.so` 及 `.orig.so`
- WSL `/root/fx30/fx30-qemu/runtime/analysis/menu-root/usr/lib/appFw.so`
- WSL `/root/fx30/fx30-qemu/runtime/analysis/menu-root/usr/lib/libosal_uipc.so`
- WSL `/root/fx30/fx30-qemu/runtime/analysis/menu-root/usr/lib/libbackup.so`
- WSL `/root/fx30/fx30-qemu/runtime/analysis/menu-root/usr/lib/libSaveLoadSettings.so`
- WSL `/root/fx30/fx30-qemu/runtime/analysis/menu-root/cp/cpapp-b.bin`

## 总结论（先读）

1. **pilot 框架和 menuui 模块都没有直接调用 `Backup_write` / `Backup_sync_all` / `SaveLoadSettingsIf`。** 两个 `.so` 的动态 undefined symbols 只有 libc/libpthread/libdl；framework 的 UIPC 功能是运行时 `dlsym(RTLD_DEFAULT, "osal_*")` 并按需调用，menuui 连这类 UIPC 调用路径都没有。
2. **CP uipc-v4 handler 是专用的 CP RAM/代码补丁服务，只响应命令字节 `0x7e`；它不是 Backup、设置写入或 `0x8280074d` 的处理器。** framework 只有在某个模块显式调用 `cp_mem` API 时才向 route `0x90030001` 发消息；menuui 不调用 `cp_mem`。
3. **`0x8280074d` 是 AP 用户态 OSAL/UIPC 动态端点 ID，不是 pilot CP route，也不是低层 Backup 端点。** 低层 Backup 同步端点硬编码为 `0x003e014d`；SaveLoadSettings 硬编码端点为 `0x82dd08fa`；pilot CP route 为 `0x90030001`。三者都不是 `0x8280074d`。
4. **最大嫌疑仍是 menuui 的 nav/lifecycle-v1：它在模块初始化时全局替换菜单/文本/按键/屏幕工厂回调，而不是懒加载或仅观察。** 该 FX30 port 的固件版本在官方数据中明确是 `unknown`；`PILOT_UI_READY` 只说明若干 GOT 原值匹配和 memory_patch 返回成功，不证明所有硬编码内部偏移在 6.01 向导路径上语义正确。
5. 根因推理优先级：
   - **高：menuui FX30 移植的硬编码地址/生命周期钩子与 FX30 6.01 首次初始化路径不兼容，破坏 UI 状态机或完成事件，进而表现为设置写入活锁/系统错误。**
   - **中：官方 FX30 patch 本身针对未知固件，CP/AP 协议或地址虽“能加载”，但并非 6.01 完整移植。**
   - **低：CP uipc-v4 handler 直接造成 AP 端 Backup/设置写入风暴。** 它默认空闲且与观察到的 dest 无交集。
   - 不能排除：QEMU 的 UIPC/Backup 模拟本身有时序缺陷；但目前“无 pilot 可手动过向导、带 pilot 在设置写入死锁”的差分更指向 pilot 注入物，尤其 menuui 的全局钩子。

---

## 1. undefined symbols：UIPC/消息/Backup 相关情况

### 1.1 `pilot_fx30.so`

命令：`aarch64-linux-gnu-readelf -Ws pilot_fx30.so`。

动态 undefined symbols 全部是普通 libc/libpthread/libdl 接口，主要包括：

- libc：`memcpy/strlen/strftime/clock_gettime/snprintf/fsync/malloc/open/close/write/memcmp/strcmp/mmap/free/nanosleep/strtoull/pread/munmap/mlock/sysconf/strstr/sscanf/mprotect/unlink/mkdir/ioctl` 等
- libdl：`dlopen/dlerror/dlsym/dl_iterate_phdr`
- pthread：`pthread_create/pthread_detach/pthread_attr_* /pthread_mutex_lock/unlock`

**undefined symbols 中没有：**

- `osal_snd_msg`
- `osal_valloc_msg_wait`
- `osal_set_msg_src`
- `osal_free_msg`
- `Backup_write`
- `Backup_sync_all`
- `SaveLoadSettingsIf*`

但这不代表 framework 没有 UIPC 能力。`.symtab`/反汇编可见本地实现：

- `cp_submit_async`
- `cp_async_worker`
- `cp_uipc_wait_ack_locked`
- `cp_uipc_send_v4_inline_locked`
- `g_cp_uipc_seq`
- `g_cp_uipc_v4_state`

源码 `reference/pilot-fx30/patch/pilot_cp_mem.c:334-348` 明确说明它是运行时解析：

```c
dlsym(RTLD_DEFAULT, "osal_valloc_msg_wait");
dlsym(RTLD_DEFAULT, "osal_set_msg_src");
dlsym(RTLD_DEFAULT, "osal_snd_msg");
dlsym(RTLD_DEFAULT, "osal_free_msg");
```

因此这些符号不出现在 undefined dynamic symbols 是正常现象。

关键点：**这些 CP/UIPC 发送路径只在 `pilot_cp_mem_read/write/patch` API 被调用时运行。** `pilot_entry.c` 只把 `cp_mem` 作为 API 暴露；`optional_features=enabled` 表示功能可用，不等于启动时自动发包。

### 1.2 `pilot_menu_ui_fx30.so`

动态 undefined symbols 更少，只有：

- libc：`memcpy/strlen/snprintf/__snprintf_chk/strncmp/memset/strcmp/strchr/strstr`
- libdl：`dlsym/dl_iterate_phdr`
- pthread：`pthread_mutex_lock/unlock`

**没有任何 UIPC、OSAL 消息、Backup、SaveLoadSettings undefined symbol。**

字符串和 `.symtab` 也未见：

- `Backup_write`
- `Backup_sync_all`
- `osal_snd_msg`
- `cp_mem`
- `uipc`

menuui 动态解析的是 SD/Fsys 文件接口：

- `Fsys_Open`
- `Fsys_Write`
- `Fsys_Flush`
- `Fsys_Close`
- `Fsys_Read`

证据：`pilot_menu_ui_fx30.so` rodata `0x9a20-0x9a60`；`write_pilot_file_fsys`/`read_pilot_file_fsys` 反汇编分别位于模块 `0x1824`/`0x1960`。

结论：**menuui 不调用 `Backup_write` 或相机设置写入 API。它只通过 Fsys 写 `/pilot/modules.jsn`、语言配置等 SD 卡文件。**

---

## 2. 官方仓库支持版本与已知问题

### 2.1 支持版本证据

`reference/pilot-fx30/docs/USAGE.md:5`：

> Target: Sony ILCE-6700 firmware 2.00, module ABI 2.

`reference/pilot-fx30/docs/USAGE.md:117`：

> CP patch Applicability: Sony ILCE-6700 firmware 2.00 only.

`reference/pilot-fx30/modules/README.md:5`：

> Compatibility: module ABI 2, Sony ILCE-6700 firmware 2.00.

`reference/pilot-fx30/modules/menu_ui/module.json`：

```json
"devices": ["a6700"]
```

FX30 是 fork 后新增目标。`reference/pilot-fx30/models.json:55-74`：

```json
"fx30": {
  "camera": "Sony ILME-FX30",
  "firmware": "unknown",
  ...
  "note": "Ported build for Sony ILME-FX30."
}
```

本地 git 最顶层提交：

```text
495970b Add Sony ILME-FX30 AP and CP UIPC v4 patch support
86490a9 Rename project to Pilot-fx30
```

该提交新增：

- `targets/fx30/ap/post_fsys_mount_dlopen.S`
- `targets/fx30/cp/uipc_v4/patch_handler.c`
- `targets/fx30/cp/uipc_v4/hook.S`
- `targets/fx30/patch.json`

但没有把 `firmware` 从 `unknown` 改成 `6.01` 或其他版本。

### 2.2 patch.json 哈希状态

`reference/pilot-fx30/targets/fx30/patch.json`：

- AP target firmware：`unknown`
- AP baseline size：`79032104`
- AP baseline sha256：`72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883`
- AP pilot-patched sha256：`7bc8582f98c06554c2e8a84e59a60c61f4bd6501b03c099bc4355d34b02f6ce5`
- CP baseline sha256：`2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247`
- CP patched sha256：`fc4cda0ea998e3f8a11563198415e8a20884edebf12ad052b408be8d2ea48226`

当前分析用文件：

- `appFw.so` sha256：`f737eefb6698fae8c3135df2d277a8ddcf3795f77e71d0cea257e65b32524257`
- `cpapp-b.bin` sha256：`fc4cda0ea998e3f8a11563198415e8a20884edebf12ad052b408be8d2ea48226`

解释：CP 文件精确等于官方 patched hash，说明 CP 补丁确实已应用。AP hash 与 patch.json 两个 hash 都不同是预期内干扰——当前 `appFw.so` 还叠加了本项目的 RAW/burst/启动等改动，不能直接用整包 hash 判断 pilot base firmware；但这恰恰强化了“patch 目标固件未被明确标识”的风险。

### 2.3 已知问题

仓库文档/CHANGELOG 没有发现以下主题的任何官方说明：

- FX30 6.01 支持
- 首次初始化向导
- 设置写入死锁
- `システムエラー` / system error
- menuui 与向导冲突

CHANGELOG 主要已知修复是 A6700 WBI 快照遮蔽问题，与本问题的设置写入路径不是同一层级。

结论：**官方材料不能证明这套 FX30 pilot/menuui 是针对 FX30 6.01 开发或验证的。版本未知不是形式问题，而是实质风险。**

---

## 3. menuui `nav=lifecycle-v1` 钩子到底钩什么

分析对象：`qemu/kit/pilot-binaries/pilot_menu_ui_fx30.so`。该二进制未 strip，函数名可读。核心安装函数是：

```text
install_pilot_menu_ui @ module offset 0x8350, size 3716
```

成功日志字符串：

```text
PILOT_UI_READY group=0x535 list=0x293 detail=0x1c3 nav=lifecycle-v1 focus=typed-layout-v2 lv=text-widget-v5
```

### 3.1 它不是被动观察者，而是全局回调替换

安装流程大致为：

1. `dl_iterate_phdr` 查找运行中的 `appFw.so` base。
2. 用 `PilotApi::memory_read` 读取多枚 appFw GOT/表指针。
3. 校验若干指针等于预期静态地址。
4. 克隆菜单表、page table、layout、controller item table、FX30 nonsetting array。
5. 在克隆表内注入 group `0x535`、screen `0x293`/`0x1c3` 与 row id `0x1f00` 起的 Pilot 页。
6. 用 `PilotApi::memory_patch` 把 appFw 的全局 GOT/表指针改到克隆表或模块 hook 函数。

因此 **hook 在模块初始化完成时已经全局生效**，不是等用户进入 Pilot 菜单才生效。

### 3.2 直接 GOT/回调替换清单

从 `install_pilot_menu_ui` 反汇编可确认的替换：

| appFw GOT/表偏移（静态 offset） | 模块替换函数 | 作用 |
|---|---|---|
| `0x47d0d48` | `pilot_set_string_rid_hook @ 0x1dd0` | 拦截 TextSprite `setString(uint32_t rid)`，识别 `0x02ffffxx` 自定义 RID；其他 RID 走原函数 |
| `0x4789590` | `pilot_btn_confirm @ 0x7310` | 0x293 列表确认键 |
| `0x46fb198` | `pilot_btn_right @ 0x3f60` | 0x293 列表右键 |
| `0x4706080` | `pilot_btn_left @ 0x4050` | 0x293 列表左键 |
| `0x4717d80` | `pilot_btn_back @ 0x6234` | 返回键 |
| `0x478f638` | `pilot_btn_back2 @ 0x6220` | 另一路返回包装 |
| `0x47145a0` | `pilot_1c3_confirm_hook @ 0x8000` | 0x1c3 detail 页确认键 |

另外它通过 `dlsym` 解析：

```text
_ZN2ux6gfxeng10TextSprite9setStringEj
_ZN2ux6gfxeng10TextSprite9setStringEPKc
```

用于把自定义 RID 转写成 C 字符串。

### 3.3 screen factory / controller / vtable 钩子

二进制中明确的 hook：

```text
pilot_1c3_view_factory_hook   @ 0x49f0
pilot_293_view_factory_hook   @ 0x4ca0
pilot_293_ctrl_enter_hook     @ 0x53a0
pilot_293_ctrl_factory_hook   @ 0x55b0
pilot_1c3_ctrl_factory_hook   @ 0x5ac0
pilot_292_ctrl_factory_hook   @ 0x26f0
pilot_260_ctrl_factory_hook   @ 0x46e0
pilot_293_view_update_hook    @ 0x47e0
pilot_1c3_view_update_hook    @ 0x16e0
```

安装函数在克隆 page table 时写入：

- `0x49f0` / `0x5ac0`：detail `0x1c3` view/controller factory hook
- `0x4ca0` / `0x55b0`：list `0x293` view/controller factory hook

运行时 factory hook 还会克隆原 controller/view vtable（32 个槽位），并替换 vtable slot +0x10：

- 293 controller vtable slot +0x10 → `pilot_293_ctrl_enter_hook @ 0x53a0`
- 293 view vtable slot +0x10 → `pilot_293_view_update_hook @ 0x47e0`
- 1c3 view vtable slot +0x10 → `pilot_1c3_view_update_hook @ 0x16e0`

原函数指针保存在 `g_orig_*` 全局变量中，非 Pilot 路径理论上继续调用原函数。

### 3.4 这些 hook 的生命周期逻辑

从反汇编和日志字符串可还原：

- 通过 appFw 内部函数读取 current group / selected row / current item。
- 用 group `0x535` 判断是否处于 Pilot 菜单。
- 用 row `0x1f00` 起的区间判断 Pilot 自定义行。
- 进入 0x293 时恢复/修正 row、item、cursor；日志：
  - `PILOT_UI_NAV ... row ... item ... cursor ... saved ... pending`
  - `enter_before`
  - `enter_after`
  - `PILOT_UI_ERR list cursor restore did not select saved item`
- `pilot_btn_confirm` 对 Pilot 行直接调用 appFw 内部 generic-open primitive，绕过原生 `is_nav` 判断；日志：
  - `pilot_open foreign_grp=... passthrough`
  - `pilot_open item=0x%x sid=0x%x`
  - `btn_confirm consumed`
  - `btn_confirm fallthrough`
- back hook 自己维护页栈：
  - `popped_sub`
  - `popped_to_root`
  - `exit grp=... reset`
  - `stay grp=0x535`
- busy dialog 0x260 有 deferred close/open 管理；`pilot_busy_on_293_enter` 会在 293 enter 后处理 busy 状态。

### 3.5 对首次初始化向导的意义

非 Pilot group 理论上 passthrough，但这不是“没有影响”：

- hook 已全局替换入口，任何使用这些 TextSprite、菜单按键、0x293/0x1c3 factory/vtable 的系统路径都会先执行模块代码。
- 模块读取并改写 appFw 内部 UI 状态时依赖大量硬编码静态 offset。
- 官方 FX30 固件版本为 `unknown`；这些 offset 无法被文档证明属于 6.01。
- `PILOT_UI_READY` 是自报成功，仅说明安装时若干读取/补丁返回 0，并不等于：
  - 所有内部函数偏移正确；
  - 克隆表尺寸/布局与 6.01 完全一致；
  - 首次初始化向导的路径兼容；
  - pass-through 无行为差异。

因此 nav=lifecycle-v1 是最可疑交集：**它不一定直接拦截 Backup 完成事件，但可能让 UI 状态机停留在错误 group/screen/cursor 状态，使设置写入完成/确认/关闭向导的后续事件永远不发生。**

---

## 4. CP uipc-v4-handler Thumb 补丁做什么

### 4.1 补丁位置与精确匹配

`patch.json` 的 CP 段：

- `receiver-hook` file offset `3510274`（hex `0x359002`）
  - before `307818b1`
  - after `18f3d5b3`
- `uipc-v4-handler` file offset `10950576`（hex `0xa717b0`）

当前 `cpapp-b.bin` 在 `0xa717b0` 的首字节与 patch.json 完全一致：

```text
30 78 7e 28 04 d0 08 b1 ...
```

Thumb 反汇编开头：

```asm
a717b0: ldrb r0, [r6, #0]
a717b2: cmp  r0, #0x7e
a717b4: beq  a717c0
a717b6: cbz  r0, a717bc
a717b8: b.w  a719f0      ; orig_nonzero_cmd
a717bc: b.w  a71a08      ; orig_zero_cmd
a717c0: mov  r0, r6
a717c2: blx  osal_msg_size
a717c6: mov  r1, r0
a717c8: mov  r0, r6
a717ca: bl   cp_patch_apply
a717ce: b.w  a719fc      ; orig_free_msg
```

这与源码 `reference/pilot-fx30/targets/fx30/cp/uipc_v4/hook.S:9-23` 一致。

### 4.2 handler 协议

源码：`reference/pilot-fx30/targets/fx30/cp/uipc_v4/patch_handler.c`。

关键定义（行 3-8）：

```c
#define PATCH_COMMAND 0x7E
#define PATCH_VER_V3  3
#define PATCH_VER_V4  4
#define PATCH_V3_LEN  20
#define PATCH_V4_HDR  8
#define PATCH_V4_ENT  6
```

v4 帧：

```text
msg[0]    = 0x7e
msg[1]    = 4
msg[2]    = flags，必须为 0
msg[3]    = reserved，必须为 0
msg[4..7] = 非零 seq
entries[] = { uint32_t dst_addr; uint16_t size; uint8_t data[size]; }
```

v3 是 20 字节单地址补丁帧，带 width/expected/replacement/seq。

### 4.3 允许写入范围与执行细节

`patch_handler.c:19-32` 注释和常量：

- code/exec：`0x00128000..0x01134000`
- 排除自身/status：`0x00b797b0..0x00b79a3f`
- data：`0x01136000..0x0167ce74`
- status slot：`0x00b79a20`
- status magic：`PTCH` (`0x50544348`)

`cp_patch_apply`（`patch_handler.c:144` 起）：

1. 校验长度、版本、flags、seq。
2. 校验目标范围和宽度。
3. v3 检查 old value。
4. 真正写入时：
   - 关 IRQ；
   - 把 DACR 改为 manager；
   - 字节写入并 readback；
   - 清 D-cache / invalidate I-cache / branch predictor；
   - 恢复 DACR 和 CPSR。
5. 向 `0x00b79a20` 写 16 字节回执：
   - `PTCH`
   - seq
   - result
   - target
6. 清零输入消息前最多 20 字节。

### 4.4 AP 侧如何使用

`reference/pilot-fx30/patch/pilot_cp_mem.c:37`：

```c
#define PILOT_CP_UIPC_ROUTE 0x90030001u
```

`pilot_cp_mem.c:411-433` / `462-492`：framework 分配 OSAL 消息后向 `0x90030001` 发送，并用 DMA 轮询 CP status slot。

重要点：**这只在模块显式调用 cp_mem write/patch 时发生。menuui 不调用 cp_mem。**

---

## 5. `0x8280074d` 这类 dest id 的含义

### 5.1 OSAL dest 位结构

`libosal_uipc.so` 的 `osal_snd_msg @ 0x5e60`：

```asm
ands w23, w0, #0x7fff   ; 低 15 位：队列/对象 index
...
tbz  w19, #15, u_osal_snd_msg
```

含义：

- bits 0-14：端点/队列 index
- bit 15：路径选择
  - `0`：走 `u_osal_snd_msg`，最终 ioctl
  - `1`：走库内内核式队列表路径
- bits 16-27：动态实例/tag（库内有 `and w19, w19, #0xfffffff` 后取 `>>16` 比较的逻辑）
- bits 28-31：高层 domain/flags（在部分校验中会被屏蔽）

`u_osal_snd_msg @ 0x3a10` 只是把 `{dest,msg}` 放进结构体，对设备 fd 调 ioctl：

```text
ioctl(fd, 0xffffffff80000004, { w0=dest, x1=msg })
```

所以这些 ID 的具体对象归属由 kernel/UIPC 注册表决定，用户态库本身不保存“0x8280074d = 某服务名”的字符串。

### 5.2 分解观察值

`0x8280074d`：

```text
bit31..28 = 0x8
bit27..16 = 0x280
bit15     = 0
bit14..0  = 0x074d
```

因此它是 **bit15=0 的用户态 UIPC ioctl 端点**，低 15 位 index 为 `0x74d`。

对比：

- pilot CP route `0x90030001`：top nibble `9`，tag `0x003`，index `1`
- 常见对照 `0x8288076c`：top nibble `8`，tag `0x288`，index `0x76c`
- Backup sync `0x003e014d`：top nibble `0`，tag `0x03e`，index `0x14d`

### 5.3 静态扫描结果

在 `appFw.so` 和 `cpapp-b.bin` 中按 little-endian 字节扫描 `0x8280074d`：**0 次命中**。

这说明它不是编译期硬编码常量，而是运行时由 `osal_dynamic_id` / kernel 注册分配或派生的动态端点。

### 5.4 它不是 Backup 或 SaveLoadSettings 的已知固定端点

`libbackup.so` 明确硬编码：

- sync endpoint：`0x003e014d`
- async endpoint：`0x003e0150`

`Backup_write @ 0x1ff0` 构造：

```asm
mov w1, #0x14d
movk w1, #0x3e, lsl #16   ; 0x003e014d
mov w2, #9                ; write opcode
bl backup_sync_msg
```

`Backup_sync_all @ 0x2294` 同样使用 `0x003e014d`，opcode 为 `0x10`。

`libSaveLoadSettings.so` 明确硬编码：

```asm
mov w0, #0x8fa
movk w0, #0x82dd, lsl #16   ; 0x82dd08fa
bl osal_reg_sync_msg_queue_cb
```

因此：

| endpoint | 含义 |
|---|---|
| `0x003e014d` | libbackup 同步服务 |
| `0x003e0150` | libbackup 异步服务 |
| `0x82dd08fa` | SaveLoadSettings 同步请求端点 |
| `0x90030001` | pilot CP UIPC patch route |
| `0x8280074d` | 其他动态 AP 用户态端点；静态证据不能归为 pilot/Backup/SaveLoadSettings |

另外，既有 `captureA-raw.txt`/`captureB7-raw.txt` 中也能看到对 `0x8280074d` 的普通 12 字节消息；**这个 dest 本身并不是异常标志**。异常在于特定场景下同一线程对同一 dest 以相同 96 字节消息高密度重发。要判读必须看 payload 的命令字和响应路径，而不是只看 dest。

---

## 6. pilot 与 Backup_sync_all / 设置持久化路径有没有交集

### 6.1 低层 Backup 路径

`libbackup.so` 是很薄的 IPC wrapper：

- `Backup_write` → `backup_sync_msg`，endpoint `0x003e014d`，opcode `9`
- `Backup_write_vsize` → opcode `10`
- `Backup_write_multi` → opcode `11`
- `Backup_sync_subsystem` → opcode `15`
- `Backup_sync_all` → opcode `16`
- async 版本 → endpoint `0x003e0150`

pilot 两个二进制没有这些符号，也没有这些 endpoint 常量或调用序列。

### 6.2 SaveLoadSettings 路径

`libSaveLoadSettings.so` 的固定 endpoint 是 `0x82dd08fa`。

`SaveLoadSettings::requestToWrite` 组包 command `0x1003`，经 `MWF::EventWrapper::SendAndRecv` 发给该 endpoint。服务端 `proc` 按 command 分派：

- `0x1001` → `procRead`
- `0x1002` → `procCheck`
- `0x1003` → `procWrite`

关键实现：`procWrite @ 0x29f8` 并不直接写 flash/Backup。它：

1. 分配内存；
2. 复制请求 payload；
3. 设置 `m_writeFlag=1`；
4. 保存 request type。

真正延迟落盘在 `sus @ 0x2c64`：它遍历缓存的 write buffer，并通过 infra callback table 调用各注册回调；这些回调最终可能调用 `Backup_write` / `Backup_sync_all`。

这非常重要：**设置写入本来就是“请求 + 延迟提交/同步”的生命周期路径。** 如果 UI 生命周期、suspend/resume、完成事件或向导关闭流程被 hook 打乱，即使没有直接改 Backup API，也可能表现为设置写入永远不完成。

### 6.3 pilot/menuui 的直接交集

直接交集：**没有证据。**

- menuui 不调 Backup/SaveLoadSettings。
- menuui 不用 cp_mem。
- framework 不自动发 CP UIPC；只提供 API。
- CP handler 不处理 Backup/设置写入。
- menuui 写自己的 `modules.jsn`/`config.txt` 走 Fsys/SD 卡，和相机 Backup 持久化不是同一文件路径。

间接交集：**存在。**

1. 都使用同一套 OSAL/UIPC 内核传输。
2. menuui 的 UI lifecycle hook 可能改变向导/菜单状态机，而 SaveLoadSettings 的真实写入依赖 lifecycle/suspend 时机。
3. 如果 hook 错误消费/重写 enter/back/confirm 或 screen factory 状态，可能造成“请求发出但完成/提交流程不到达”。

---

## 7. 根因推理

### 7.1 为什么不首先怀疑 CP uipc-v4 handler

证据链：

1. CP handler 只响应消息首字节 `0x7e`。
2. AP 侧 pilot 只向 route `0x90030001` 发这种消息。
3. menuui 不调用 cp_mem；没有其他模块时应没有 CP patch 流量。
4. 观察到的风暴 dest `0x8280074d` 与 `0x90030001` 不同。
5. Backup/SaveLoadSettings 使用完全不同 endpoint。
6. CP handler 的执行上下文在 CP 协处理器，不直接消费 AP UI 线程的 96 字节消息。

所以 CP 补丁“版本不明”仍然是风险，但**它不是当前消息风暴的直接发送者或处理器**。除非另有一个模块主动调用 cp_mem 并形成回环；当前 menuui-only 场景没有证据支持这一点。

### 7.2 为什么 menuui nav/lifecycle-v1 更可疑

证据链：

1. menuui 在首次向导完成前就已经初始化并全局安装 hook。
2. hook 覆盖文本 RID、确认/方向/返回键、0x293/0x1c3 factory/controller/vtable enter/update。
3. 这些不是被动 tap，而是改变控制流的替换。
4. 内部逻辑依赖大量硬编码 appFw offset，但 FX30 target firmware 官方标记为 `unknown`。
5. 即使菜单结构注入成功，也只证明“在运行时结构里出现”，不证明首次初始化向导的所有原生路径不受影响。
6. 设置持久化是延迟/lifecycle 驱动；UI 状态机卡死可间接表现为 Backup/设置写入不死但永远等不到完成。

### 7.3 对“96 字节同一消息风暴”的解释边界

目前静态证据能确认：

- `0x8280074d` 不是 pilot CP route；
- 不是低层 Backup endpoint；
- 不是 SaveLoadSettings 固定 endpoint；
- 它是一个动态 AP 用户态端点。

但不能只凭 dest 判定消息属于哪个上层服务。需要 payload 前几个字节/命令码和接收端注册回调才能定名。已有对照日志里同 dest 的普通 12 字节消息说明这个端点本来就会周期性使用；异常重点是**96 字节 payload 和重发循环**。

---

## 8. 修复/验证建议（按优先级）

### A. 先做矩阵隔离，不改动 QEMU 当前独占实例

后续有实验窗口时，至少跑四组：

1. stock + 无 pilot
2. AP pilot framework only，无 menuui、无 CP patch
3. AP pilot framework + CP patch，无 menuui
4. AP pilot framework + menuui，无 CP patch

如果只有第 4 组死锁，基本坐实 menuui；如果第 2/3 组也死锁，才上升 framework/CP 协议嫌疑。

### B. menuui 改为延迟安装

不要把 nav hooks 在模块 init 时全局装上。建议：

- 首次初始化向导完成前完全不 patch GOT/page/menu table；
- 等用户第一次进入 custom settings/menu 时再安装；
- 或检测“非 wizard/normal shooting state”后才安装；
- 卸载/异常时恢复所有 GOT 原值。

这是最符合证据的修复方向。

### C. hook pass-through 加硬门槛

当前只靠 group `0x535` 和全局状态推断。建议所有 hook 先检查：

- 安装完成标志；
- 确实由 Pilot open 进入的 active token；
- 当前 screen/controller/view 指针属于 Pilot 克隆对象；
- 不满足时**第一指令级直接跳原函数**，不读取/不写任何 appFw 内部状态。

特别是 `ctrl_enter`、view update、button handlers，不能在 wizard 期做 cursor/group修正。

### D. 重新定向 FX30 6.01 精确固件

必须建立 `sdk/pilot_target_fx30_fw601.h` / target 数据：

- 以未修改 FX30 6.01 `appFw.so` 重新计算 baseline hash；
- 对 menuui 的每个 GOT offset、factory offset、cursor offset、layout 尺寸、nonsetting array 尺寸做 6.01 证据链；
- 不要只验证少量 GOT preimage；
- 对所有“预期静态函数地址”做反汇编签名校验。

### E. CP 侧保持功能开关但默认静默

- framework 启动时不要发 v4 probe；
- 只有模块真正调用 cp patch API 才发；
- menuui-only 场景应保证 CP 流量为零；
- 若需进一步排除，允许构建 `PILOT_FEATURE_CP_MEMORY=0` 的 framework 做对照。

### F. 解码 `0x8280074d` 的接收端

静态下一步建议：

1. tap/记录 `osal_reg_msg_queue_cb`、`osal_reg_sync_msg_queue_cb`、`u_osal_dynamic_id` 的注册参数；
2. 建立 endpoint → callback 地址 → 所在 ELF 偏移映射；
3. 对 96 字节 payload 前 16/32 字节做命令字解析；
4. 对比无 pilot 正常过向导时同 endpoint 的消息序列，找出缺失的 response/ack。

---

## 9. 最终判断

**pilot 与 Backup/设置持久化没有直接 API 交集；CP uipc-v4 handler 也与 `0x8280074d` 无直接交集。** 当前证据更支持“menuui 在未明确的 FX30 固件上全局安装侵入式 UI lifecycle hooks，干扰首次初始化向导状态机，从而间接阻断设置写入提交/完成”的模型。

`PILOT_UI_READY` 不能被当作 6.01 兼容性证明；它只是模块自报的安装完成。真正的验收必须包括：首次初始化向导通过、设置持久化完成、原生菜单导航无回归。当前这三项还没有被证明。
