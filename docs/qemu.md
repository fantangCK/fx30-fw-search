# QEMU 部署与操作

在 Windows + WSL2 中运行索尼 ILME-FX30 6.01 官方固件。最终效果是原厂菜单显示在 Windows 桌面窗口中，并通过按键注入链导航。

固件文件是索尼版权物，本仓库不提供。需要合法持有 FX30 6.01 官方更新包并自行提取。上游模拟器基础是 [chocotan/fx30-qemu](https://github.com/chocotan/fx30-qemu)（MIT）。

## 架构

```text
Windows 桌面 ← WSLg 窗口 ← qemu-system-aarch64（补丁版）
                                  ├─ FX30 官方内核
                                  ├─ bootin.elf → im.elf → appFw.so
                                  └─ 原厂菜单系统

keypad.py → /tmp/navq → navdriver.py → 串口 shell → guest fx30-input → 原厂输入回调
```

相机没有键盘输入设备。QEMU 窗口里的键鼠事件对相机无意义，所有操控都走注入链。

## 环境要求

- WSL2 Ubuntu 24.04。
- QEMU 命令行保留 `-m 24576`：这是为了覆盖索尼固件固定的高位物理地址布局，不代表宿主会实际常驻 24GB。2026-12-10 短时实测：QEMU `VmSize` 约 28GB，但启动后 `VmRSS` 仅约 4.35GB。
- `C:\Users\<你>\.wslconfig` 建议显式限制为 16GB；过大的 WSL 上限只会放大宿主内存压力，不能修复 guest 内核异常：

```ini
[wsl2]
memory=16GB
processors=8
```

- 每次启动新的 QEMU 实验前，在 Windows PowerShell 完整重启 WSL：

```powershell
wsl --shutdown
```

等待约 10 秒再打开 Ubuntu。隔夜或多次实验后的 WSL 可能积累 D-state 进程、`/proc` 抖动和 WSLg 衰竭。

## 编译 QEMU

在 WSL 内以 root 或 sudo 执行：

```bash
apt-get update && apt-get install -y build-essential ninja-build meson pkg-config \
  libglib2.0-dev libpixman-1-dev libgtk-3-dev libsdl2-dev libseccomp-dev \
  libfdt-dev python3 python3-venv clang lld dosfstools cpio gcc-aarch64-linux-gnu \
  zlib1g-dev libslirp0 git

git clone https://github.com/chocotan/fx30-qemu /root/fx30/fx30-qemu
```

下载 QEMU 11.1.2，应用上游三个索尼补丁，再编译 `aarch64-softmmu`。参考脚本：

```bash
qemu/build-qemu-wsl2.sh
```

产物按上游约定放在：

```text
/root/fx30/fx30-qemu/runtime/sources/qemu-11.1.2/build-sony-ui/qemu-system-aarch64
```

## 固件导入

准备索尼官方 ILME-FX30 6.01 更新包 `BODYDATA.DAT`：

```text
SHA256 33f287f322990b20796cafcd968d130fac04228f5b620b823f407b09a02428f9
```

把文件放到上游克隆约定的 firmware 目录后，在 **WSL 原生文件系统**执行：

```bash
cd /root/fx30/fx30-qemu/runtime/analysis
python3 fx30_import.py
```

成功标志类似：

```text
FX30_PREPARED ... files=4349
```

不要在 `/mnt/c`、`/mnt/e` 或 Windows 文件系统里解包/打包固件。权限位和符号链接会损坏，典型结果是 `Failed to execute /init (error -13)` 内核恐慌。

## 安装增强 kit

在 WSL 内：

```bash
cp -r /mnt/e/ProgramProject/Builder/fx30-fw-search/qemu/kit /root/fx30-kit
cd /root/fx30-kit
bash install.sh /root/fx30/fx30-qemu
```

kit 主要内容：

| 文件 | 作用 |
|---|---|
| `overlay/tools/patch-appfw-rawmenu.py` | RAW 菜单 v2 补丁器，三槽 15 字节 |
| `overlay/tools/stage-ui.py` | 打包器，支持 `FX30_RAW_MENU` / `FX30_APPFW_BURST` |
| `overlay/tools/run-ui.py` | 验收器 |
| `overlay/runtime/analysis/fx30_qemu.py` | 速度优化版 QEMU 配置 |
| `navdriver.py` | 队列式按键导航和帧转储 |
| `keypad.py` | 终端键盘映射 |
| `fx30-start*.sh` | 启动脚本 |
| `ppm2png.py` | PPM 转 PNG |

## 编译 guest 件并打包

```bash
cd /root/fx30/fx30-qemu
bash tools/build-ui.sh

# 基线
python3 tools/stage-ui.py

# RAW 菜单补丁
FX30_RAW_MENU=1 python3 tools/stage-ui.py

# 连拍菜单补丁
FX30_APPFW_BURST=1 python3 tools/stage-ui.py

# 组合；字节不重叠
FX30_APPFW_BURST=1 FX30_RAW_MENU=1 python3 tools/stage-ui.py
```

guest 件必须在 WSL 内编译。Windows/MSYS2 交叉产物可能把 `.interp` 写成 Windows 路径，guest 中表现为 `not found`。

若遇到 `Logical sector size is zero`，删除残次的 `runtime/analysis/simulation/ui-card.fat` 后重新打包。重建卡镜像时使用 32KB 簇（例如 `mkfs.vfat -F 32 -s 64`），否则相机扫 FAT 过慢，数据库初始化可能卡住。

## 启动和操控

Windows 侧可运行：

```text
qemu/fx30-start.bat
```

WSL 侧直接运行：

```bash
/root/fx30-start.sh
sudo python3 /root/keypad.py
```

启动通常需要 3–5 分钟。`console.log` 的关键标志：

```text
FX30_GUEST_READY
FULL_SOUND_OWNER_READY
FX30_SESSION_APP_STARTED
```

首屏像素映射对话框中，“取消”默认高亮，直接按一次回车。不要先按方向键把高亮移动到 OK；无传感器像素映射会卡死。

keypad 常用键：

| 键 | 功能 |
|---|---|
| 方向键 / `waxe` | 菜单方向 |
| 回车 | ENTER |
| `m` | MENU |
| `f` | Fn |
| `h` / `s` | 半按 / 全按快门 |
| `d` | 截图 |
| `p` | 探针，输出 `/root/probe.txt` |
| `q` | 退出 keypad |

每键会自动转储 `menu-runs/<run>/frame-*.ppm`。转换 PNG：

```bash
python3 ../../ppm2png.py .
```

队列还支持 `DUMP` 和 `IMLOG` 特殊命令。`IMLOG` 经串口读取 guest `/tmp/im.log` 中的标记日志，要求收到完整定界后才写入 run 目录；异常监视器下不应继续发送 shell 命令。RAMFX 的采集封装见 `ramfx/menu-back-probe.sh` 和 `ramfx/menu-back-collect.sh`。

开机宏写在 `/root/bootseq.txt`，用逗号分隔：

```bash
echo 'ENTER,MENU,LEFT,DOWN,RIGHT' > /root/bootseq.txt
```

## 已知限制

- QEMU 无 CMOS，不能验证真实出片。
- TCG 软模拟慢，按键响应通常为数秒。
- `smp>1` 已验证会拖慢串口往返，不要作为提速手段。
- 多轮菜单操作可能遇到上游未解的 `vpool_alloc` 渲染停顿。
- 索尼内核在 QEMU 下可能触发 `mm/slab.c:2984` 并进入异常监视器；这是环境性问题，不能直接归因于某个菜单补丁。
- `Backup_save=0` 时菜单设置不跨重启持久化。

### `mm/slab.c:2984` 长运行崩溃的当前结论

2026-12-10 对 238 个本机 run 的复核结果：

1. 当前证据中的“QEMU 崩溃”不是 `qemu-system-aarch64` 宿主进程死亡，也不是 WSL OOM；是 guest 内核触发 `BUG_ON(page->active >= cachep->num)` 后进入 `Exception>`。该断言位于 Linux 4.9.337 `mm/slab.c:2984`，含义是 slab 空闲/部分链表里出现了“没有可用对象”的 slab，通常由 double-free、越界写或其它内核内存破坏提前造成。
2. oops 里的 `Comm` 往往只是踩到既有破坏的“受害者”，不是根因。本机已见 `uipc_dumper`（proc inode 分配）、`get_finger_prin` 和 `AppFw`（tmpfs 写时的 radix-tree 分配）三类；即使把 `get_finger_print.sh` 替换成 `exit 0`，它仍可能作为短命脚本进程踩雷，所以不能把该脚本当作根因。
3. 无 RAMFX/Pilot 的原厂 stock 对照也在约 700 guest 秒崩溃；RAMFX 长运行在约 6000–9200 guest 秒崩溃。因此这是 QEMU/索尼内核组合的环境性缺陷，不是某个菜单模块的专属 regression。
4. guest 内存布局极端特殊：5GiB DDR 中约 4.0GiB 被 `memrsv` 保留，guest `MemTotal` 只有约 1.9GiB。已确认额外资源区（sound/ramfb/DMM/pin）的 `memrsv` 字符串被内核解析；当前没有证据支持“ramfb 与 buddy allocator 重叠”是主因。
5. 长 run 的内核日志时间戳可达数千秒，不等于真机或宿主经过了相同时间。`stability.jsonl` 的 `guest_clock` 只是日志尾部最后一个匹配时间戳，不是实时采样；静默时可保持旧值或为空。`FX30_QEMU_ICOUNT=1` 对应 `shift=auto,sleep=off`；[QEMU 文档](https://www.qemu.org/docs/master/system/invocation.html)说明 `sleep=off` 可在 vCPU 空闲时直接跳到下一个定时器截止点，并非禁用时间跳跃。该模式仍复现同一 BUG，不能当作修复，也不能据此排除时序影响。
6. 现有 observer 会把大量记录同时写 `/dev/console` 和不断追加的 `/tmp/menu-load.log`；启动脚本 historically 还会枚举 `/proc/<pid>/task` 和 `maps`。这些不是已证根因，但会放大内存压力、serial I/O 和分配频率。新的 RAMFX 启动默认关闭 thread probe，`navdriver` 会在 run 目录写 `stability.jsonl`（host RSS、console 大小、guest 时钟），后续按它做 A/B 判断。

补充复核：

- `ramfx-native-20261210-234610-dNq1` 的 CPIO 虽注释了 `sbin/initrc/insmod_drv2` 的 `ioexp`，但 `simulation/session.sh` 仍加载该模块，串口有 `MOD_OK ioexp=0`，转储亦列出了 `ioexp`。此轮不是有效的模块对照。
- `ramfx-native-20261210-235039-82Vs` 在启动阶段进入 monitor。该路径的 navdriver 只处理 `DUMP`/`QUIT`，队列中的 `SER:help` 在到达串口写入前被丢弃；没有回应不能说明 monitor 不支持串口输入。
- [FX30 上游 HEVC 报告](https://github.com/chocotan/fx30-qemu/blob/HEAD/report/2026-11-04-fx30-hevc30/problems.md)记录了同一 slab 断言，也另记一次 `find_get_entries` 故障，明确未证明两者同根。目前未定位首次破坏，不能归因于某个闭源模块、缺失的硬件应答或某版 TCG。
- 可交互基线使用 `--stock-control --no-bootseq`：保留 `menu-observe.so` 提供的模拟 OSD，但不自动按键。`--no-observe` 会移除 OSD 启动代码，不是等效的无日志模式；QMP 能抓取占位图不代表相机画面初始化。用实际画面和串口完成标志分别判定显示与响应。
- 若做模块 A/B，检查最终 CPIO 的实际加载脚本及 guest `/proc/modules`，以模块确实缺席且 AppFw 启动为有效前提；记录首次异常时间区间，而非把最后一条遥测当作崩溃时刻。
- guest 输入桥仍有键码白名单；非白名单按键不会到达相机。

**SLAB 现场复核（`ramfx-stock-20261211-001731-Lc9x`）：**

- 原厂对照成功绘图、响应按键后在宿主约 242–251 秒触发异常。monitor 串口的 `help`、`task`、`call`、`reg` 和只读 `dq` 有回包。原始快照见该 run 的 `monitor-readonly.txt` 和 `monitor-slab-snapshot.txt`。
- 对同一固件 `vmlinux.bin` 按 `0xffffff8008080000` 反汇编：`0xffffff80081834f0..34fc` 比较 `[x0+0x18]`（`page->active`）和 `[x27+0x24]`（`cachep->num`），不小于时跳至 `0xffffff80081838b8`。现场为 `6 == 6`；快照确认出错页属于 `proc_inode_cache`，其链表节点仍是 `slabs_partial` 的首项。该节点的后两项都是 `active=5`，前后链接一致，不能简单解释为随机链表指针损坏。
- 本机 27 个有该断言的 RAMFX/stock 日志中，19 个指向 `proc_inode_cache`（`6 == 6`），8 个指向 `radix_tree_node`（`7 == 7`）；cache 名称由现场对象的 name 指针与相同固件映像中的字符串核对。不同运行的出错页并不固定。覆盖的不止一个 cache，不能把某次调用栈的当前任务当作根因。
- 优先在调试镜像中仅对这两个 cache 记录 `page->active` 变化及链表迁移，重点检查持有 node list lock 时完成 refill/free 后的链表状态，保留最近一次迁移与调用者。若常规路径日志没有记录到字段变化，再对已知异常页复现定点跟踪，并区分 CPU 写和设备侧写入。不要屏蔽断言或绕过链表首项作为修复。

QEMU 定点跟踪（不修改 guest 镜像）：安装更新后的 `fx30_qemu.py`，在 WSL 中启动
`FX30_QEMU_GDB=1 bash ramfx/start.sh --stock-control --no-bootseq`。复制启动输出的 `Run:` 路径；
确认应用启动后，运行：

```bash
FX30_SLAB_RUN=/root/fx30/fx30-qemu/runtime/analysis/menu-runs/<run> \
  gdb-multiarch -nx -batch -x qemu/kit/slab-watch.py
```

调试连接仅使用本地私有 Unix socket。跟踪器监视一个页描述符的计数、前后链接和所属 cache，
按事件写入 `slab-watch-*.jsonl`。默认选历史上重复出现的页，可用 `FX30_SLAB_PAGE` 改选。
命中断言时 `matched=true` 表示监视的是本轮出错页；否则本轮只能确认断言，不能判定谁写坏了它。
同一次合法链表迁移有多次写入，不应把中间快照本身判为异常。观察点可能改变运行时序，
且不能保证抓到设备侧写入；未观察到写入不等于排除设备模型。

第一次实测 `ramfx-stock-20261211-003352-zuw0`：观察点记录了 23 次字段变动，
随后正常拦到 `proc_inode_cache` 的 `6 == 6` 断言，但本轮出错页不是所监视页
（`matched=false`）。因此这轮验证了跟踪器和异常取证链，没有定位首次异常写入。

需要覆盖任意页时，用同样的 GDB 启动方式，将 `-x` 指向
`qemu/kit/slab-cache-trace.py`。它保留两个目标 cache 各最近 2048 次已完成的
补充、扩容和回收事件，同时对进入 full 链表的页动态挂有界写观察点：默认/硬上限
4 个（`FX30_SLAB_FULL_WATCHES` 可调小），页离开 full 时摘下，refill 页可逐出较早的
grow 页；`FX30_SLAB_PRIORITY_PAGES` 可给历史受害页优先权。检测到非法回收迁移、
异常 active 写入、断言或中断时保存为 `slab-cache-trace.json`。它不拦截所有内存写入，
调试断点也会影响时序，因此只用于独立取证轮次。实跑时应在 navdriver 出现
`READY, settling` 后立即 attach；等待应用完全启动或 NAVLOOP 可能已错过早期破坏。

两轮按 cache 追踪结果：

- `ramfx-stock-20261211-004532-5QzC`：故障页 `0xffffffbf017a05b0` 在 `free_block` 完成回收时已经是 `6/6`，却被挂到 `slabs_partial` 尾部。后来补充分配扫描到该页，触发 `mm/slab.c:2984`。
- `ramfx-stock-20261211-005119-KeBm`：另一页 `0xffffffbf017a13e8` 在最后一次已记录的 refill 后是 `6/6`，在下一次回收执行减法前已是 `7/6`。这次回收确实执行了 `7 → 6`，随后仍将页放进 partial。第一次异常计数变化在这两个观测点之间，来源未捕获。该轮继续运行后另见 `put_pid` / `proc_evict_inode` 缺页异常；尚未证明它与计数异常是同一次破坏。
- 第三轮 `ramfx-stock-20261211-074927-IcrT` 用有界满页写入跟踪捕获了首次异常计数变化。跟踪器最多持有 4 个写观察点：页进入目标 cache 的 full 链表才挂 `page+0x18`，开始离开 full 时摘下；refill 页可逐出较早的 grow 页；本轮另用 `FX30_SLAB_PRIORITY_PAGES` 优先盯住历史受害页。`0xffffffbf017a0578` 在 refill 后以 `6/6` 挂上观察点，随后捕获到 `6 → 7`。
- 命中写入是 guest CPU store，不是无 CPU 记录的设备侧改写。观察点停在 `0xffffff800816f27c`，前一指令 `0xffffff800816f278` 是 `stlxr w2, w1, [x0]`；`x0=page+0x18`、`w1=7`。该原子递增 helper从 `0xffffff8008165968` 调用，属于 `insert_page`/`vm_insert_page` 的 `get_page` 引用计数路径。`struct page` 的 refcount 偏移 `+0x18` 与 slab 页的 active/inuse 偏移重叠，所以一次正常语义上的 refcount+1 在 slab 视角表现为 active `6 → 7`。
- 调用链首帧 LR 为 `0xffffff8000600168`；本轮 `stream2` 模块基址是 `0xffffff8000600000`，这正好是 `stream2.ko` `.text+0x164` 的 `bl vm_insert_page` 返回地址。`stream2.ko` 反汇编显示其 mmap 路径把用户传入的一组 `(phys,size)` 按 `vmemmap + ((phys >> 12) - (memstart_addr >> 12)) * 56` 手工换算成 `struct page *`，再逐页调用 `vm_insert_page`。
- 命中瞬间同步快照到 stream2 当前描述符 `(phys,size)=(0x424000000,0xdc000000)`，`memstart_addr=0x400000000`。受害页描述符 `0xffffffbf017a0578` 的 vmemmap index 是 `0x6c019`，对应物理页 `0x46c019000`；它落在 stream2 缓冲区 `[0x424000000,0x500000000)` 内，也落在内核命令行 `memrsv=0xCFC00000@0x430400000:uc` 覆盖范围内。
- 因此当前已验证的直接机制是物理页双重所有权：stream2 按保留/专用内存语义映射的物理页，同时又被 buddy/slab 当作普通可分配页分给 `proc_inode_cache`。异常 active 增长是 `vm_insert_page` 的 refcount 副作用，不是 `free_block` 首次写坏，也不是随机越界写。

根因与修复（2026-12-11 破案并验证）：

- 双重所有权的来源已查明：initrd 加载地址 `0x440000000` 本身就在大型保留区 `memrsv=0xCFC00000@0x430400000:uc`（`[0x430400000,0x500000000)`）内，也在 stream2 缓冲区范围内。内核 memrsv 解析器对所有后缀类型（含 `:uc`，表上限 16 条，本配置恰好 16 条）都正确执行 memblock 保留；但 initramfs 解包后 `free_initrd_mem()` 把 initrd 占用页直接退回 buddy，**覆盖掉这些页上的 memrsv 保留**。buddy 随后把它们分给 slab，stream2 又按设计映射同一物理页，形成碰撞。决定性证据：全部历史受害页（`0x46c004000..0x46c05c000`，横跨三轮取证）100% 落在 initrd 内存范围 `[0x440000000,0x46c756800)` 尾部窄窗口——正是释放后进 buddy 的确定性页面簇。
- 修复（纯 QEMU 板级侧，不改内核/固件、不屏蔽断言）：`fx30_qemu.py` 的 `INITRD_ADDR` 从 `0x440000000` 移到 `0x500100000`——板子额外声明、不属任何 memrsv 的内存区，避开 0x500000000 处 8KiB pin-control 缓冲。同时 `DDR_BYTES` 从 5GiB 扩到 8GiB（`0x200000000`）：initrd 不再重叠 memrsv 后其 746MB 在解包期间真实占用常规内存，boot 峰值（镜像 746MB + rootfs 解包 ~800MB + 内核 ~150MB ≈ 1.7GB）超过原来 ~1.2GB 的可用量，5GiB 配置会在 `unpack_to_rootfs` 里 OOM panic——第一轮流式修复实测复现了这个 OOM，扩内存后解决。QEMU 24GiB 内存是惰性分配，声明更大不耗宿主。
- 验证 `ramfx-stock-20261211-081746-xayk`（stock 对照、无按键自动化）：修复前同配置 **26 秒**即崩进 exception monitor；修复后连续运行 **492 秒以上**，`kernel BUG`/`Exception`/`panic`/`OOM`/`stream_mmap` 错误全部为零。中途注入 27 个菜单按键（MENU/方向/ENTER/FN），菜单真实翻页、帧正常转储，仍零异常。gdb 旁证：5 个历史受害页描述符的 owner(+0x30) 全为 NULL、inuse 为 0——memrsv 页不再进 slab。stream2/声效/应用启动标记全部正常。

仍然成立的边界：

1. 不能宣布实机有同样问题。实机 bootloader 加载的是 16MB 小 initrd 且放在 `kemco.txt` 指定的 `0x408000000`，不压 memrsv；这个碰撞是 QEMU 用 ~730MB 全量 rootfs cpio 当 initrd 才有的板级布局问题。
2. 不能宣布 QEMU 设备模型写坏了内存。命中明确是 guest CPU 在 `vm_insert_page` 路径的原子写；设备模型不参与这条因果链。
3. `insert_page` 在 `get_page` 前还会增加 `struct page+0x1c` 的 mapcount；修复前它同样落在 slab 元数据上，但主证据链以 +0x18 的 active 腐蚀为准。

## 故障排查

按这个顺序检查：

1. WSL 是否完整重启，内存是否充足，是否只跑一个 QEMU 实例。
2. initrd 是否为 plain `newc` cpio，不要 gzip。
3. 固件解包和打包是否在 WSL 原生 ext4 中完成。
4. `.sh` / `.py` 是否带 CRLF；必要时在 WSL 中执行 `sed -i 's/\r$//'`。
5. `ui-card.fat` 是否为全零残次文件。
6. 是否有旧 `navdriver` 偷吃 `/tmp/navq`。
7. `console.log` 是否进入 `Exception>` 或出现 `kernel BUG at mm/slab.c:2984`。

杀进程时避免匹配自身：

```bash
pkill -f 'navdriv[e]r'
pkill -f 'qemu-system-aarc[h]64'
```

后台驻留使用：

```bash
setsid nohup ... </dev/null
```

Windows 与 WSL 之间拷贝文件后用 `ls` 验证目标确实存在；`/mnt/e` 偶发静默失败。

## 真机部署警告

QEMU 验证只说明菜单链、取值链或运行时内存行为。真机固件补丁是另一条高风险路线：任何固件修改后必须清理 WBI（Warm Boot Image），否则相机可能从旧快照恢复。仓库不提供相机端固件刷写步骤。
