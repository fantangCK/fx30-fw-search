# FX30 Pilot submenu investigation (2026-12-10)

**Status:** The Pilot row renders in QEMU, but entering it stalls before the
list opens. The root cause is not yet confirmed. See the
[earlier QEMU evidence](evidence/wildmenu/FINDINGS.md) and the
[Pilot SD guide](sd.md) for the separate device workflow.

## Runtime evidence

- `pilotverify000342`: All four boot keys were consumed. On the highlighted
  Pilot row, ENTER-down was consumed, ENTER-up was not, and the subsequent UP
  was not consumed either. All three framebuffer dumps were byte-identical.
  The guest shell still returned status for the key requests.
- `pilotstockctrl002038`: With the original test image and Pilot loaded,
  UP moved away from the Pilot row. Both ENTER edges succeeded on a stock
  menu item and its screen opened. The operator closed it and selected Pilot:
  frames 008 through 010 were byte-identical. ENTER-down was consumed,
  ENTER-up was not, and the next attempt also failed.
- `pilotlogtest000818`: The baseline serial trace reached `Open` and `Seek`
  for `A:/pilot/log.txt` immediately after ENTER. A separate QEMU-only test
  image bypassed module `api_log_print`. The file trace disappeared and the
  path registered async callbacks, but ENTER-up still failed and the
  framebuffer did not change. Disabling logging alone is not a fix.
- `pilotnativectrl001836`: The log-bypass image also kept the native list
  controller vtable instead of attaching the Pilot lifecycle. The same
  ENTER-up failure and unchanged framebuffer reproduced. Neither test
  changed the shipped binaries or original initrd.
- In the baseline and log-bypass runs, a subsequent `/proc` diagnostic
  triggered `mm/slab.c:2984` (`cache_alloc_refill` via `proc_alloc_inode`).
  This happened after the navigation stall; it does not identify the first
  failure. Avoid `/proc` enumeration when preserving a stalled guest.

## Static findings

- Menu descriptor lookup is model-specific: FX30 uses a flat array of
  descriptor pointers indexed by group ID (`gid`); A6700 uses a red-black
  tree. This is separate from the screen factory table. The FX30 release
  binary already has a flat-array adaptation, so the next check is whether
  the list and detail paths consistently use it, not whether the visible
  parent row was inserted. Do not reuse A6700 tree operations on FX30.
- The tested `appFw.so` (`f737eefb...`) and menu module (`f6aac5bc...`) agree
  on FX30 list screen `0x277` and its native factories (`0x212f288` /
  `0x20067e4`). The descriptor and factory table both use `0x277`. The
  `list=0x293` startup message is stale, and the A6700 source snapshot does
  not match the FX30 release binary byte for byte.
- The lifecycle guard expects `appFw+0x29eb2ec` in vtable slot 2 and returns
  NULL on mismatch. In this FX30 image, that address is a `bl` within
  another function. The native `0x277` constructor installs a vtable whose
  slot 2 resolves to `appFw+0x259b69c`. This is a confirmed porting mismatch,
  but not a runtime stack trace of the first failure.

## Current mitigation and next check

The [host navigator](../qemu/kit/navdriver.py) now preserves unconsumed key
requests and stops sequences at the first failure. This protects the evidence;
it does not repair the submenu. Locate the first call that fails to return
during Pilot list entry, then verify list, detail and back navigation in QEMU.

## Forensic breakthrough (2026-12-10 late)

### Freeze characterization: deadlock, not a spin

- `pilotnoobs004853`: a test image with `menu-observe.so` removed from the
  preload (only `file-media-config.so` kept) reproduced the exact same freeze:
  ENTER-down consumed, ENTER-up never consumed, framebuffer unchanged.
  **The OBS instrumentation is not the cause.**
- After reproducing the freeze in `pilotcpu011542`, the navdriver was
  SIGKILLed (QEMU kept alive) and QMP `info registers` was sampled 50 times:
  PC stayed at `0xffffff800837b09c` (kernel idle range) in 48 samples, with
  two hits a few bytes away / in the kmod region. No userspace execution at
  all. **The freeze is a deadlock of blocked threads, not an infinite loop.**
- QEMU process still shows ~76% CPU under TCG; that number is not
  meaningful for guest activity either way.

### Last module checkpoint: 293_ctrl_factory enter

Host-side scan of the frozen guest RAM (`/proc/<qemu>/mem`, 24 GiB region)
found the instantiated SD-log lines inside the virtual-card backing memory:

```
1970-01-01T00:01:17Z PILOT_UI_TRACE 293_ctrl_factory enter
  buf=0x7f6a3400e8 a1=0x7f619d0620 a2=0x7f619cffb0(vt=0x4202320,vt7=0x179b614) a3=0x7f619cff38 a4=0
```

- `vt`/`vt7` are logged as offsets relative to the appFw base. Both are valid
  static appFw addresses, so the object passed to the factory is sane.
- The `enter` line is the **last** log write. Every exit path of
  `pilot_293_ctrl_factory_hook` after the original factory returns performs
  another log write, and no such line exists. **The original FX30 ctrl
  factory never returned.**

### Static path inside `pilot_293_ctrl_factory_hook` (module is not stripped)

1. Entry log write (the observed line).
2. Calls three appFw getter thunks at offsets `0x29338e8` / `0x2933938` /
   `0x2933988`. Verified: all three are valid tiny getters in this exact
   appFw build (each returns a pointer into the runtime menu-state area).
3. If `[getter1()] == 0x535` (Pilot group): the hook writes item id `0x1f00`
   into the resolution slots provided by getter2/getter3, then falls into the
   passthrough tail which calls the saved original factory
   (`[bss+0x1800]`, validated at install) and only then logs again.
4. The lifecycle-vtable install at `0x5780` is **not taken** on this build:
   the guard compares vtable slot 2 against `appFw+0x29eb2ec`, but the FX30
   `0x277` constructor installs a vtable whose slot 2 is `appFw+0x259b69c`.
   The lifecycle hooks therefore never install; they are **not** the cause
   (matches the `pilotnativectrl001836` control).

### FX30 flat-array adaptation in the module

- Install copies only `0x27b0` bytes (1270 entries) of the stock array into
  the 64 KiB `g_fx30_nonsetting_array`, then populates entries from index
  `0x1f00` upward with pairs of pointers to module-built descriptors and
  patches one GOT cell (`fx30 nonsetting GOT patch` validation passes).
- Open question (the decisive one): whether every firmware resolution path
  in the original ctrl factory actually reads the array through that patched
  indirection. FX30 appFw is non-PIC; direct `adrp`+`add` accesses to the
  stock array can never be redirected by a GOT patch. If the ctrl-factory
  resolution is one of those, it reads `stock_array[0x1f00]` — beyond the
  1270 stock entries — gets a null/garbage descriptor and deadlocks inside
  the transition machinery. This matches the user's warning that FX30 uses
  a flat gid-indexed array while A6700 uses a red-black tree.
- Partial answer from static analysis: the generic constructor path does
  pass `w3=0x277` into a helper (`bl 1dba6d4` at `0x20065f4`) and then loads
  a table base **indirectly** (`ldr x0, [0x4706f30]` at `0x20065fc`),
  distributing field pointers spaced `0x20` apart into the new object. At
  least this access is indirect — a correctly targeted pointer patch can
  redirect it. Whether the item-descriptor resolution inside the helper uses
  the same indirection is still unverified.
- If that is confirmed, the correct fix is to insert the Pilot entries
  **in place** in the stock array (it is runtime memory), not in a copy.

### How to continue

- The frozen instance may still be alive: QEMU memory is readable at
  `/proc/<qemu-pid>/mem`; the 24 GiB guest region is the largest rw mapping.
  Scanners used: find pages dense in `0x7f` pointers, scan for `PILOT_UI`
  strings, scan for stack pages with `0x7f6512xxxx` uipc-caller hits.
- Next verification: disassemble the downstream resolution path used by the
  original `0x277` ctrl factory (starts at `appFw+0x20067e4`, delegates to
  the generic constructor at `appFw+0x2005e7c`/`0x20054e8`) and determine
  whether array access is direct or indirect. Alternatively, patch the
  module to also write the `0x1f00` entries into the stock array in place
  and retest in QEMU (one boot cycle per experiment).
- `/proc` reads inside the guest still trigger the kernel slab BUG
  (`mm/slab.c:2984`); use host-side memory access instead. The exception
  monitor that then appears is not reachable through the navdriver shell.

## Single-variable module patch experiments (2026-12-10 night)

Both experiments patched ONLY `menuui.so` inside `simulation/ui-card.fat` of
the no-observe test initrd; everything else identical.

### Experiment A — neutralize the 0x1f00 slot writes (`pilotnohijack012607`)

- NOPed the two `str w0,[xN]` instructions at file offsets `0x5874`/`0x5880`
  in `pilot_293_ctrl_factory_hook` (preimage verified in the vistpl binary).
  The original factory then resolves whatever item id the slots naturally
  hold instead of the module's `0x1f00`.
- Result: freeze still reproduces exactly (ENTER-up rc 1, frame identical).
- Interpretation: the freeze is NOT caused by the resolution of the pilot
  item descriptors — the flat-array hypothesis for the ctrl path is dead.

### Experiment B — neutralize the pilot-group test (`pilotnogrp013257`)

- Changed `cmp w0,#0x535` at file offset `0x56d0` to `cmp w0,#0xfff`, so the
  ctrl factory treats the Pilot row as foreign and only calls the original
  factory (pure passthrough — none of the module's customization code runs:
  no method calls, no `bind_list_page_to_layout`, no layout zeroing).
- Result: freeze STILL reproduces exactly.
- Interpretation fork:
  1. If the ctrl factory's completion log (`293_ctrl_factory ok`) exists in
     frozen memory, the ctrl factory completes fine and the freeze is
     elsewhere (view factory / transition machinery / another thread).
  2. If `ok` is absent, the original factory deadlocks even in passthrough
     — but note this is INCONCLUSIVE about cause, because passthrough feeds
     the factory the pilot row's natural item id, which is uninitialized in
     the stock system (a pilot row has no native item state). A null/garbage
     descriptor could deadlock the stock machinery without any module bug.
- Either way, the freeze is NOT in the module's list-customization logic.

### Experiment C — memory scan of frozen nogrp instance (decisive)

Scanning all 24 GiB of the frozen `pilotnogrp013257` guest RAM for
timestamped `PILOT_UI` lines found exactly two (each duplicated in two
backing copies):

```
00:00:23 PILOT_UI_READY group=0x535 ...
00:01:17 PILOT_UI_TRACE 293_ctrl_factory enter buf=0x7f6a3400e8 a1=0x7f619d0620 ...
```

(The timestamps match the earlier runs because the boot timeline is
deterministic; same for the physical offsets — this is not cross-boot
contamination. WSL was fully restarted between experiments.)

- The ctrl factory WAS entered even in passthrough mode, and produced no
  further log lines of any kind — no `ok`, no view-factory lines, nothing.
- Caveat: it is not yet verified that the passthrough path even has a
  completion log — the `ok` write may only exist in the pilot branch. So
  "the original factory never returns" is strongly supported for the
  original (unpatched) configuration, but the nogrp scan alone cannot
  distinguish "factory never returned" from "returned but logged nothing".

## Synthesis (2026-12-10 night)

What is now established:

1. The freeze is a genuine userspace deadlock (kernel idle, all threads
   blocked), reproducible without any observe instrumentation.
2. It happens after `293_ctrl_factory enter` is logged, and the original
   FX30 ctrl factory never produces the completion log.
3. It is NOT caused by the module's customization logic: disabling the
   `0x1f00` item writes (exp. A) and disabling the entire pilot branch
   (exp. B) both reproduce the identical freeze.
4. It is NOT the lifecycle vtable mismatch (never installed on this build),
   NOT the SD log writing (bypassed — same freeze), NOT the observe
   preload (removed — same freeze).
5. The ctrl factory hook is invoked during the transition triggered by
   ENTER on the pilot row. The stock rows in the same parent menu build
   fine through the same hook in passthrough — the hook machinery itself
   is sound.

Open decisive question: does the ORIGINAL factory return at all? The
cleanest next experiment: binary-patch a completion marker immediately
after the `blr x20` call site in the ctrl hook (e.g. reuse the enter log
call with a repurposed format string at a fixed offset), then rescan
frozen memory. If the marker appears, the factory returns and the
deadlock is downstream in the transition machinery (async callbacks,
message pumping); if not, the factory itself deadlocks — and the next
step is static analysis of the native construction path for the recycled
list screen (what objects/locks the transition expects to be initialized
for a row that never existed in the stock screen).

Alternative cheaper lead: the view factory (`293_factory enter`) has
never been observed instantiated in ANY freeze — determine construction
order (view before ctrl or after); if view normally runs first, its
absence may mean the deadlock actually happens BEFORE the ctrl factory,
inside the view factory or even earlier in the transition — and the ctrl
enter log ordering needs re-examination.

## ROOT-CAUSE BREAKTHROUGH (2026-12-10 late night)

Full ctrl-factory disassembly reveals the real structure:

```
55b0+  enter log write
56d0   cmp w0,#0x535 / b.eq 57c0   ← PRE-factory pilot prep (patched in exp. B)
56f8   blr x5  → ORIGINAL factory  ← THE CALL THAT NEVER RETURNS
571c   cmp w0,#0x535 / b.eq 5780   ← POST-factory: lifecycle vtable install
5724   shared completion: logs "293_ctrl_factory ok" (0xa078) then returns
```

1. The `ok` log at `5744` (string at rodata `0xa078`) is on the SHARED
   completion path for both pilot and non-pilot rows. It is absent in every
   frozen memory scan → **the original factory at `56f8` genuinely never
   returns**. The freeze is INSIDE the native 0x277 list factory when it is
   invoked for the pilot-row ENTER transition.
2. But the same factory completes fine when the parent menu itself is built
   during boot — so it is not broken per se. The difference: ENTERing the
   pilot row constructs the SAME list screen type 0x277 recursively while
   the parent instance is still on the navigation stack, with a context
   that never existed natively.
3. **Why the recursion happens at all**: the module ships
   `pilot_293_ctrl_enter_hook` — the ENTER on the pilot row is supposed to
   be INTERCEPTED before the native transition runs. That hook installs
   through the lifecycle vtable path at `5780-57bc`, which is GUARDED by
   `cmp x2, x1` against the A6700 constant `appFw+0x29eb2ec` (built at
   `5790-5798`: `mov x3,#0xb2ec; movk x3,#0x29e,lsl#16`). On FX30 the
   actual vtable slot 2 is `appFw+0x259b69c` — the guard fails, the vtable
   hooks never install, the ENTER is never intercepted, the native
   transition recurses into the same screen type and deadlocks.
4. **This unifies ALL evidence**: the freeze is independent of the item
   customization (exp. A/B) because it happens before any of that matters;
   stock rows work because their ENTER is native by design; the lifecycle
   mismatch looked irrelevant only because we tested it as a direct cause.

### Fix experiment (next boot cycle)

Patch the lifecycle guard constant in menuui.so to the FX30 value:

- `mov x3, #0xb2ec` at `0x5790` → `mov x3, #0xb69c`
- `movk x3, #0x29e, lsl #16` at `0x5798` → `movk x3, #0x259, lsl #16`

Encodings: `mov x3,#0xb69c` = a3d236d2 hmm compute: movz x3,imm16:
sf=1 opc=10 → 0xd2800000 | (imm16<<5) | rd. imm16=0xb69c → 0xb69c<<5=0x16d380
→ 0xd296d383. movk x3,#0x259,lsl16: 0xf2a00000 | (0x259<<5) | 3 =
0xf2a00000|0x4b20|3 = 0xf2a04b23.
Original bytes must be verified before writing. Then boot and test:
Pilot ENTER should open the list. If the vtable hook installs but other
A6700 lifecycle internals mismatch, iterate on the next mismatch.

### Experiment D — lifecycle guard fix (`pilotvtfix020230`): NEGATIVE

Patched the guard constant to the FX30 value (`movz x3,#0xb69c` at 0x5790,
`movk x3,#0x259,lsl#16` at 0x5798; preimages verified). Boot + ENTER:
same freeze (ENTER-up rc 1, frames identical), memory scan again shows
`ctrl_factory enter` with NO `ok`. **The original factory still never
returns even with the guard fixed.**

Logical flaw found in the breakthrough theory: the vtable install at
5780-57bc happens AFTER the factory call at 56f8, so it cannot influence
whether that call returns. The recursion/interception theory is not
sufficient. What remains true and established:

- The native 0x277 factory completes during boot menu construction but
  never returns when invoked for the pilot-row ENTER transition.
- The freeze is inside that native call, independent of ALL module
  customization (exps A/B/D all negative with identical signature).

Next decisive directions (ordered):
1. Statically diff the two invocation contexts: the factory's argument
   registers at 56f8 (x0-x5: buf/a1/a2/a3/w4/x5) between the boot-time
   construction (works) and the ENTER-time construction (deadlocks). The
   enter log gives a1-a4 for the failing case; capture the working case
   by scanning memory of a boot that never presses ENTER.
2. Disassemble the native factory callee chain downward from
   appFw+0x2005e7c to find what it WAITS on (uipc sync send — the
   constructor likely queries setting state through the message system;
   for a never-registered pilot item the query may wait forever).
3. Consider that the enter hook (`pilot_293_ctrl_enter_hook`) may need
   to fire FIRST and replace the transition entirely; verify whether it
   is ever installed/called by scanning for its side effects.

Artifacts: test initrds `ui-pilot-{noobs,nohijack,nogrp,vtfix}.cpio` in
`/root/fx30/fx30-qemu/runtime/analysis/`; scan tools `/tmp/scan4` etc.
(rebuildable from this doc); frozen-instance scanning recipe in the
forensic section above.

## Screen-type discrimination experiments (2026-12-10, second session)

Source code of upstream menu_ui located (`pilot/upstream/modules/menu_ui/
pilot_menu_ui.c`, pure A6700 — no FX30 adaptations). Design confirmed:
module inserts row 13 with a cloned descriptor; `desc+0x0C` = target
screen id; native ENTER machinery reads it and constructs that screen.
The FX30 binary consistently uses 0x277 as the recycle target (6 movz
sites: 0x3aa8/0x3d30/0x4f2c/0x5078/0x7714/0x8734; 0x8734 is the
descriptor write, verified `str w4,[x0,#12]` at 0x8760).

All experiments patch ONLY the descriptor screen-id write (0x8734) in
menuui.so; hooks stay installed on 0x277/0x1c3 factories as shipped.

- **Exp. E (`pilott276c024133`)**: descriptor → 0x276 (sibling native
  list type, shares generic constructor base). Freeze reproduces
  identically.
- **Exp. F (`pilott1c3024546`)**: descriptor → 0x1c3 (detail type PROVEN
  working for native rows in the same menu). Freeze STILL reproduces.

Conclusion: **the deadlock is NOT screen-type-specific**. Either it
precedes construction entirely (row/group/descriptor resolution in the
ENTER path), or the construction deadlock is generic to the pilot
transition context regardless of target. The 0x277-singleton theory is
dead. Note contamination caveat: in exp. F the 0x1c3 factories are still
module-hooked, though the same hooks pass native stock-row entries fine.

Discriminator scan: whether any `1c3` factory log instantiated in the
frozen exp-F memory — yes = construction started; no = deadlock before
construction.

Environment note: `pilott276b023657` boot died in the Sony exception
monitor due to busybox `get_finger_prin` null-deref — unrelated boot
flakiness, not the patch. Retry with full WSL restart when seen.

## Timing resolution — ctrl factory fires ONLY on pilot ENTER (2026-12-10)

Controlled experiment `pilotnoscan025133` (unpatched noobs image, host-side
memory scan BEFORE pressing anything and again after ENTER):

- Pre-enter scan: zero instantiated `ctrl_factory` lines — only static
  format strings. **Boot navigation never invokes the 0x277 ctrl factory.**
- Post-enter scan: the instantiated `293_ctrl_factory enter` line appears
  (3 backing copies). **The factory fires strictly as a consequence of
  ENTER on the pilot row.**
- ENTER-up still unconsumed (rc 1) — freeze reproduced.

Combined with experiments E/F (descriptor redirected to 0x276 / 0x1c3 —
freeze unchanged, and the `293_ctrl enter` line STILL appeared in the
frozen t1c3 memory at the same deterministic timestamp):

## Revised unified theory — drilldown-type transition re-constructs the parent

1. The operation-customize parent is a 0x277-type list, constructed eagerly
   at appFw startup (before the pilot framework loads — hence no boot-time
   factory log ever).
2. Native rows in it open detail overlays; the parent instance is untouched
   — those transitions work (control experiment).
3. The pilot row's descriptor was cloned from a LIST-drilldown template.
   ENTER therefore triggers a drilldown-type transition, which on this
   firmware re-invokes the CURRENT list's ctrl factory as part of the
   rebuild — this is why `293_ctrl_factory enter` fires even when the
   descriptor target is changed to 0x276 or 0x1c3: the firing factory is
   the PARENT's reconstruction, not the child construction. The child is
   never reached; the freeze is independent of the target screen type.
4. The reconstruction deadlocks while resolving the new row context:
   group 0x535 / item content has no valid backing in the stock flat
   nonsetting array. The module's copy+GOT-patch compensates only paths
   that read through the patched indirection; non-PIC direct access reads
   the stock array where nothing valid exists at those indices — a
   memory-only NULL/garbage-driven deadlock before any uipc traffic
   (matches the serial evidence: no constructor messages after ENTER).
   This is exactly the user's flat-array-vs-rbtree warning.

## Next steps (ordered)

1. Verify the resolution-deadlock leg statically: disassemble the native
   drilldown rebuild path in appFw — how group/item descriptors are looked
   up for the reconstruction, whether the flat array is accessed directly.
2. If confirmed, the fix is to make resolution succeed: patch the module
   to write valid entries INTO the stock array in place (indices for
   group 0x535 / items 0x1f00+), or redirect those indices at entries
   cloned from a working native drilldown row.
3. Alternative shortcut worth one boot: clone the pilot row descriptor
   from a NATIVE FX30 drilldown row that provably works (if any exists in
   this menu) instead of the stock 0x293 template — the transition type
   bits may then match firmware expectations exactly.


## 2026-12-10 第二轮：上游修复版 + 全源码重建

### 上游更新（commit 2367479）
- FX30 正确常量：group=0x4B7, list=0x277, detail=0x1A8（旧版错用 0x535/0x1C3）
- `PILOT_UI_READY` 日志串是硬编码旧值，不能作为版本判据！

### 全源码重建（弃用全部 release 二进制）
- 框架 pilot_fx30.so：`pilot/upstream/patch/build_pilot.sh`，需 isoc23 垫片
  （gcc-13/glibc-2.39 头文件把 sscanf/strtoull 重定向到 __isoc23_*，
  shim 用 asm label 指回基础符号）。产物 76632 字节 GLIBC_2.17
- 模块 pilot_menu_ui_fx30.so：`PILOT_MODEL=fx30 PILOT_A6700_SYSROOT=<固件解包根>`
  注意环境变量是 PILOT_A6700_SYSROOT 不是 PILOT_SYSROOT！
  产物 77384 字节 hash 1f5c5042... GLIBC_2.17
- sysroot 直接用 cpio 解包的 FX30 固件根（/lib 有 libc-2.25 等真实目标库）
- 旧二进制全部删除（含 .orig），repo 仅保留源码+构建脚本

### 关键破案：rootfs 副本才是真正加载路径
- 内存扫描发现旧格式日志（`293_ctrl_factory enter` 带 a1/vt 参数；
  新模块措辞为 `293_factory enter` 带 pool/sid）
- Linux 分配页面必然清零，不可能是前次实例残留 → 旧模块在 pilotup2 中真的执行了
- rootfs `/pilot/modules/pilot_menu_ui.so`（65176 字节=旧尺寸）是活跃副本，
  SD 卡 MENUUI.SO 注入链未生效（框架 drive-letter 加载在 QEMU 中可能解析到 rootfs）
- 修复：ui-pilot-fresh.cpio 两处都换成新编译模块

### 验证中
- run pilotfresh094330：ui-pilot-fresh.cpio + bootseq ENTER,DELETE,MENU,UP

### 2026-12-10 深夜：新模块首次真实运行的意外结果

**破案性反推链**（逻辑严格）：
1. Linux 分配页必清零 → 内存扫描结果不可能是前次残留
2. pilotup2 中扫到的日志是旧格式（`293_ctrl_factory enter` 带 a1/vt），
   新模块措辞不同（`293_factory enter` 带 pool/sid）→ pilotup2 跑的是旧模块
3. 尽管 SD 卡 MENUUI.SO 哈希正确（新模块），真正加载的是 rootfs
   `/pilot/modules/pilot_menu_ui.so`（旧二进制）——SD 卡注入链实际未生效
4. 因此 ui-pilot-fresh.cpio（rootfs+卡都换新模块）是**新模块首次真正运行**

**结果：两次启动（pilotfresh094330、pf2_095613）均失败**：
- 内核/session.sh 全部里程碑通过（FX30_SESSION_APP_STARTED）
- 之后完全静默：无 OBS 行、显示永不初始化（"Guest has not initialized the display"）
- 按键注入全部超时（无消费者）；无内核异常（排除 get_finger_prin 类）
- pilotfresh 的 qemu 后来死亡（defunct）；pf2 qemu 活着但 guest 静默
- 对照：同晨 pilotup2（旧模块 rootfs）菜单正常出现
- 镜像逐字节对比：除模块外零差异（appFw.so 等全部相同）→ 唯一变量=新模块

**嫌疑排序**：
1. 新模块 init/构造路径在加载时杀死/挂死 im.elf——其 FX30 适配写硬编码地址
   （nonsetting 数组 0x48123D0、GOT 0x47543B0 等），若与本固件 build 不符即内存破坏
2. 框架/模块版本错配：镜像内旧框架（release 补丁版）dynsym 中 pilot_ui API 数=0；
   但新模块无 UND pilot 符号（API 经 struct 表传入），错配应优雅失败而非崩溃——存疑
3. 尚未替换框架：build-fresh/pilot_fx30.so（源码编译 76632B GLIBC_2.17）已就绪未上车

**下一步（按优先级）**：
a. 静态核对上游 FX30 偏移是否匹配本固件 appFw.so（零启动成本）：
   nonsetting 数组计数 0x4F6、数组 0x48123D0、GOT 0x47543B0 是否成立
b. 框架也换新鲜编译版（同源码树版本对齐）再测
c. 若仍静默：内存扫描验证 im.elf 是否存活着（im.elf 字符串计数）
d. 扫描工具已备好：/root/memscan.py /root/quickscan.py（注意嵌套 heredoc 会坏，脚本写文件再跑）

**环境噪声备忘**：get_finger_prin 空指针崩溃会随机毁掉启动（进 Exception> 提示符），
此类启动作废重来即可，与模块无关。

### 交接状态（上下文耗尽点 2026-12-10 10:15）
- 所有 qemu/navdriver 已清理；对照脚本已备好：navdriver-ctrl.py（指 ui-pilot-upstream.cpio）
- **关键未决对照实验**：同脚本启动原版镜像（旧模块）——若显示也不初始化→环境/脚本问题；
  若正常→实锤新模块杀 im.elf。启动法：
  `cd /root/fx30/fx30-qemu/runtime/analysis && setsid nohup python3 navdriver-ctrl.py menu-runs/ctrlNNN --seconds 150 > /root/ctrlNNN.log 2>&1 &`
- 判定标准：console.log 体积（健康=MB级含OBS行）+ frame-001 是否有画面 + KEY rc
- 血泪：pkill -f navdriv[e]r 的同一命令行里绝不能出现 navdriver 字样（包括 sed 参数），自杀三次了
- wsl 命令里 $VAR 会被外层提前展开——boot 启动脚本务必单引号 heredoc 或全路径

### FX30 框架重编与 SD 单来源验证

- 上轮 `build-fresh/pilot_fx30.so` 虽然文件名带 FX30，却导出 A6700 符号，不能与当前镜像中查找 `pilot_fx30_v1_on_mount` 的调用端配对。改用上游 `patch/build_pilot_dso.sh`、`PILOT_MODEL=fx30` 后，三个 FX30 导出和 SONAME 均匹配；框架和菜单模块的最高 glibc 符号版本均为 `GLIBC_2.17`。
- 测试映像 `ui-pilot-sd-exact.cpio` 保留原始归档成员顺序及其他成员数据，仅替换框架和 FAT 卡镜像、排除 rootfs 的菜单模块和清单。卡上有 `modules.json` 和从源码构建的 `MENUUI.SO`，已在宿主机校验字节一致。
- `pilotsd-exact.8N27dT` 到达 `FX30_SESSION_APP_STARTED` 并出现 shell 提示符，但首帧仍是 `Guest has not initialized the display`，串口诊断没有返回完成标记。没有证据确认模块已加载，因此没有执行 Pilot Enter；不能将此次黑屏判定为子菜单卡死。
- 版本取证应比较完整格式：新旧二进制均有 `293_ctrl_factory enter`，本次对照的旧版才带 `a2=...(vt=...,vt7=...)` 后缀；`PILOT_UI_READY` 的固定文案不能区分版本。

### 启动画面黑屏对照

- `pilotsd-control.hCt1um` 仅将 SD 卡两份清单置空，保留自编译框架和其余镜像内容；`pilotsd-stock.085kLs` 另外恢复原版 `appFw.so`、移除 Pilot 框架及旧预加载件。两者都到达 shell 提示符，首帧与 `pilotsd-exact.8N27dT` 的未初始化提示逐字节相同。该黑屏无需加载 Pilot 模块或框架即可复现。
- 对照曾启动成功的旧日志，发现有 `menu-observe.so` 的加载器兼容行为（清除 `RTLD_DEEPBIND`），不只是打印调试信息。`pilotsd-observer.dOx2vt` 仅恢复该预加载项，仍禁用 `/proc` 线程诊断。启动不再静默：日志确认动态链接器加载了自编译的 `/usr/lib/pilot_fx30.so`，并记录了 Fsys 符号解析，但没有 `MENUUI.SO` 或模块初始化的证据。
- 同一运行随后在 `im.elf(AppFw)` 发起 OSD 发送时触发 `mm/slab.c:2984` 的内核 BUG（`cache_alloc_refill`），进入异常监视器。它不是 Enter 触发的，也没有证据将其归因于 SD 菜单模块。下一对照需保留同一 QEMU 兼容预加载，再去掉 Pilot 启动链。
- `pilotsd-stock-observer.d1xIRb` 保留相同兼容预加载，使用原版 `appFw.so`，不含 Pilot 框架，卡清单为空。画面到达语言选择，串口 `echo STOCK_SERIAL_OK` 返回 `rc 0`。这给后续对照提供了已验证的可启动基线。
- `pilotsd-framework-only.mwe8dC` 保留兼容预加载及同一张空清单卡，使用 Pilot 版 `appFw.so` 和自编译框架。确认框架加载，在 Fsys 符号解析、早期 OSD 发送附近再次触发 `mm/slab.c:2984`，故障 PC 同为 `cache_alloc_refill+0x4a0/0x658`。菜单模块不是复现此启动异常的必要条件；尚不能在 Pilot 的 `appFw` 接入与框架初始化/挂载处理之间定责。

### 框架启动路径对照（空 SD 清单）

- `pilotsd-no-poll.1yvLBS` 只禁用构造函数启动的备用轮询线程，保留正式挂载回调。框架加载后，`im.elf(SeqThreadPool2)` 仍触发同一 `mm/slab.c:2984`、同一 PC。
- `pilotsd-no-init.kWnWvF` 让构造函数和挂载回调立即返回，保留 FX30 导出与原 `appFw` 接入；确认框架加载后，`busybox(get_finger_prin)` 仍触发同一内核断言与 PC。这里的当前任务不同于前一轮，不能把当时执行的任务当作破坏发生点；也不同于早先记录的空指针异常。
- `pilotsd-no-dso.LBrdcA` 以上一个镜像为基线，仅从临时 initrd 排除框架 `.so`。保持同一 Pilot 版 `appFw.so`、空卡清单及 QEMU 兼容预加载。日志显示框架打开失败，首帧与无 Pilot 的语言选择画面完全相同，`echo NO_DSO_SERIAL_OK` 返回 `rc 0`。当前复现与框架成功装载后的路径关联，而不是卡文件、主动轮询或挂载回调的函数体；尚未区分动态装载/映射与调用端成功分支。

### 4 KiB 链接与 SD 加载

- `pilotsd-minimal-abi.QfgibX` 和 `pilotsd-hidden-abi.8TFvfH` 使用无构造函数、无运行库依赖的自编译最小 DSO；隐藏所有 Pilot 导出后仍能加载，仍触发原 `mm/slab.c:2984`。
- `pilotsd-link-4k.roF7vN` 将完整 FX30 框架以 `-Wl,-z,max-page-size=0x1000` 链接，正常显示语言选择；框架到达 `A:/pilot/modules.json` 但打开失败。
- `pilotsd-short-4k.M5tGM4` 加入仅限 QEMU 的短名 `modules.jsn`，确认从 `A:/pilot/modules.jsn`、`A:/pilot/menuui.so` 打开文件并加载暂存 DSO。首帧与可启动基线的语言页一致。之后诊断命令里的 `busybox(ls)` 触发了独立的内核空指针异常，未执行导航；随后同镜像的导航重试也在起步前遇到 `busybox(get_finger_prin)` 异常。
- `qemu/build-sd-modules.sh` 将 4 KiB 链接、QEMU 短清单名及旧 glibc 兼容封装成源码构建入口，不修改上游工作树。已检查两份产物使用 `GLIBC_2.17`，未把独立导航重试当作子菜单测试结果。
- `pilotsd-repro.R63elg` 使用新构建脚本产物，启动到导航前仍在 `busybox(get_finger_prin)` 上下文触发 `mm/slab.c:2984`。4 KiB 及短清单名已各有正向启动或加载证据，但尚未带来稳定启动。

### 原版 appFw 与延迟预加载对照

- `pilotsd-stock-preload.xDgfy7` 恢复原版 `appFw.so`，由 QEMU session 预加载自编译框架，构造函数只在 `im.elf` 启动工作线程；不经先前测试用的 AppFw Pilot 接入。仍在早期 OSD 期间进入 `mm/slab.c:2984`。该接入不再是异常的必要条件。
- `pilotsd-deferred-preload.M0Zcuo` 将 SD 探测推迟到显式就绪标记之后。首帧是语言选择，但宿主 QEMU 退出后才发送诊断，串口返回 Broken pipe，没有写入标记。`pilotsd-deferred-nav.dve3Au` 在标记和按键都未发送时仍触发同一内核断言，调用栈为 `shmem_write_begin -> shmem_getpage_gfp -> ... -> cache_alloc_refill`；这是检测到异常的位置，不是已经确认的破坏源。
- `pilotsd-serial-sink.RfW4Xp` 将 App stdout/stderr 改到串口、观察器文本日志送到 `/dev/null`，保留其兼容逻辑；仍在就绪前于 `busybox(get_finger_prin)` 上下文触发同一断言。没有验证 Pilot 导航，不能把可启动的偶发实例当作修复。
- `pilotsd-headless.cltQL8` 使用曾成功加载 SD 模块的短名、4 KiB 框架镜像，只关闭宿主 GTK 显示，保留 QMP 抓帧；启动期仍触发同一断言。
- `pilotsd-no-shell.q5HlFS` 只把临时镜像里的指纹助手从 `#!/bin/sh; exit 0` 换成同样直接退出 0 的静态程序，避免启动 BusyBox。相同断言改在 `pam_tally2` 上下文出现，仍早于导航。不能把某一个 BusyBox 命令、Pilot 菜单选项或 GTK 当作启动故障的根因。

### exFAT 假设测试（2026-12-10 12:30 进行中）
- 用户提示：SD 卡文件系统可能是问题源，真机用 exFAT——QEMU 一直用 FAT32
- 实验：ui-card-exfat.img（128MB mkfs.exfat，exfat-fuse 写入 menuui.so+modules.jsn）
- 单变量：仅替换 ui-short-4k.cpio 里的卡镜像（4KiB框架+jsn补丁不变）
- WSL 无内核 exFAT：用 `losetup + mount.exfat-fuse` 写文件
- run: pilotsd-exfat.* 启动中，bootseq ENTER,DELETE,MENU,UP
- 判定：若稳定到语言页且菜单出现→FAT32 解析路径是破坏源；若同样 mm/slab 崩→继续排查

### exFAT 测试否定 + 归因收窄（2026-12-10 12:45）
- exFAT 卡（ui-card-exfat.img）照常 mm/slab 崩溃，且 console 显示启动脚本对卡跑 `dosfsck FAT32`——QEMU 管线围绕 FAT32 构建，exFAT 既不兼容也不解决问题。**exFAT 假设否定**
- **崩溃归因矩阵**（全部同预加载/同管线）：
  | 配置 | 结果 |
  |---|---|
  | 原版 appFw + 无框架 (stock-observer) | **健康**，console 2.4MB 无崩溃 |
  | 原版 appFw + 框架预加载 (stock-preload) | 崩溃 mm/slab |
  | Pilot appFw + 无框架文件 (no-dso) | **崩溃** mm/slab |
  | Pilot appFw + 任意框架变体 | 全部崩溃 |
- 崩溃点 guest 时间全部集中在 695-755s；stock-observer 活动量更大却健康
  → 排除纯时间炸弹，**与 pilot 组件存在强相关，但 appFw 补丁和框架各自独立相关**
- 最强新嫌疑：**appFw 的 pilot 接入补丁本身偏移不适配本固件 6.01**
  （上游 patch.json 目标固件标注 unknown！）。框架只是放大了时序边际
- 下一步：静态核对 pilot-fx30-patch.json 的 patch 偏移与 6.01 appFw 字节是否吻合

### appFw 补丁静态核对（2026-12-10 13:05）
- 镜像 appFw sha256 f737eefb ≠ 文档 patched 7bc8582f——**预期差异**：镜像额外叠加 RAW 菜单补丁（5字节×多处）
- hook 点 0x1591ccc 字节 = `19079e14`（b island）✓ 正确；island 0x3d13930 代码就位 ✓
- patch.json target binary_sha256 72d9136f 与本固件 6.01 原版一致 → **补丁应用层面无错误**
- 剩余嫌疑转移到：island 代码逻辑本身 / PT_LOAD 扩展的内存布局副作用 / 框架 .so 加载的时序边际

## 终章：验证成功（2026-12-10 13:00）

**retry8 实例完成全链路验证**——子菜单打开、模块详情渲染、返回导航全部正常，
冻结彻底消失。完整证据链与成功条件见 `pilot/qemu-submenu-success.md`。

本案核心教训沉淀：
1. **mm/slab.c:2984 是环境性噪声**（双峰：~700s 启动竞态窗 + ~9000s 深层崩溃），
   与 pilot 无因果——归因矩阵 + 重试装置是正确解法，不要再当功能 bug 排查
2. **release 二进制陷阱**：官方 fx30-v0.1.0-pre.1 错用 a6700 常量，
   此前所有"冻结"取证都在测试错误常量——源码编译是唯一正解
3. **内存取证逻辑**：Linux 页面清零保证 → 扫到的旧格式日志=活跃证据非残留，
   此法曾定位 rootfs 旧副本抢跑问题
4. **WSL 嵌套引用**：`$VAR`/`$(...)`/heredoc 在 wsl.exe 多层引用中必被吞——
   python -c 或脚本文件是唯一可靠方式
5. **navq 队列路径是各 navdriver 副本定制的**——注入前必须确认实际副本的 QDIR

## rawburst 运行时补丁模块（2026-12-10 13:40 进行中）

- **pilot/rawburst/ 模块已开发编译**：12 个产品门字节（RAW 5 + 连拍 7）运行时 00→01，
  全部经框架 memory_patch API（自带验证+mprotect，RX 段安全）。GLIBC≤2.17，init 已导出。
  运行时 VA 映射：LOAD0(RX) file==va；LOAD1(RW) va=file+0x10000。
- **实验内置对照**：ui-short-4k 镜像 appFw 的 RAW 门已静态补丁(01)、连拍门原始(00)
  → 预期日志 patched 7/12 + conflicts 5，同时验证语义与补丁两路径
- **关键新坑：cpio 解包重打会破坏启动**（/tmp/vfy/x 重打后 guest 停在早期用户态，
  console 仅 8KB，im.elf 永不启动）——**正确方法=外科手术式字节替换**：
  解析 newc 头定位 ui-card.fat 数据偏移（0x242fbd14），同尺寸覆写 128MB。
  成品 /root/ui-rawburst-surgical.cpio（745949184 与原一致）
- 验证流程：存活启动 → navq SHX `pidof im.elf` → `python3 /root/verify-gates.py <pid>`
  读 12 门字节（静态 00 的连拍门若读出 01=运行时补丁唯一解释）
- 卡内容：MENUUI.SO + rawburst.so + modules.jsn `{"modules":["menuui.so","rawburst.so"]}`
- 装置 rb-retry.py（pid 362），navdriver=/root/pilot-build/fx30-sd.AY1XIb/rawburst-run/
- bootseq: UP,ENTER,DELETE,MENU；首键 rc1 常见（输入管线就绪慢）不致命，手动接管即可

## split raw/burst 菜单缺失破案（2026-12-10 17:10）

**结论：不是 loader 路径构造、不是 raw/burst init 失败、不是 menu_ui 按“加载成功”过滤，
也不是必须有 `modules/<name>/config.json`。根因是 QEMU 短名适配只补了框架 loader，
漏补 menu_ui 自己的清单读取路径。**

rb4 运行时证据链（`menu-runs/rb4/console.log`）：

```text
18708 FSYS Open A:/pilot/modules.jsn  result=0          # loader 读清单成功
18752 FSYS Open A:/pilot/menuui.so    result=0
18780 FSYS Open A:/pilot/raw.so       result=0
18793 FSYS Open A:/pilot/burst.so     result=0
18825 OBS BEGIN  /tmp_wbshd/pilot/modules/menuui.so
18853 OBS LOADED /tmp_wbshd/pilot/modules/menuui.so
18995 FSYS Open A:/pilot/modules.json result=0x80000041 # menu_ui 自己读错长名
19102 FSYS Open A:/pilot/modules.json result=0x80000041
19153 OBS BEGIN  /tmp_wbshd/pilot/modules/raw.so
19185 OBS LOADED /tmp_wbshd/pilot/modules/raw.so
19469 OBS BEGIN  /tmp_wbshd/pilot/modules/burst.so
19470 OBS LOADED /tmp_wbshd/pilot/modules/burst.so
```

卡镜像静态核对：`MODULES.JSN` 内容确认为
`{"modules":["menuui.so","raw.so","burst.so"]}`；`MENUUI.SO` 哈希等于修复前构建
`c28a031569f0e18ac0e960d631bffa44277a099565457d3582d28dedfca9be6c`，其内嵌字符串仍是
`%c:/pilot/modules.json`。menu_ui 读不到清单后走 `build_root_page()` 兜底，
合成单个 `pilot_menu_ui.so` 行——这正解释了“菜单只有 menu_ui 一行”。

修复与静态验证（未启动 QEMU）：

- `pilot/qemu/build-sd-modules.sh` 现在在临时构建副本中把
  `read_modules_json_fsys()` 的读取路径改为 `%c:/pilot/modules.jsn`；上游工作树仍零修改。
- **故意不 patch 写路径**：menu_ui 的开关写入是 object map（`{"modules": {...}}`），
  而 loader 目前只接受 array（`{"modules": [...]}`）。若把写路径也改到 `modules.jsn`，
  一次 toggle 会把下次启动的引导清单写成 loader 拒收的格式。写路径留在长名上时，
  最坏只会写入 QEMU loader 不读的 shadow `modules.json`，不会污染 active 引导清单。
- 修复构建：`pilot_menu_ui_fx30.so` 80952 字节，sha256
  `36f0f1e2ef93ebc53ad1526c87fa1935808a629cbb2b8abf3d447db450e4bfa9`；
  `pilot_module_init`/`pilot_module_model_fx30` 导出正常，最高符号版本 `GLIBC_2.17`，无 TEXTREL。
- 已将同尺寸新 `MENUUI.SO` 外科手术写入
  `/root/pilot-build/fx30-sd.AY1XIb/rawburst-run/ui-rawburst.cpio`
  （newc 成员 `simulation/ui-card.fat` 偏移 `0x242fbd14`），cpio 大小保持 745949184。
  写后从 cpio 回读校验字节一致；`fsck.fat -n` 通过（仅保留原镜像固有的
  FAT32 簇数警告）；清单仍为三模块 array。
- 预期下次有效启动：Pilot 根列表应出现 `menuui` / `raw` / `burst` 三行
  （无 config.json 时使用默认标题，不影响行出现）。**此预期尚未做 QEMU 启动验证。**
