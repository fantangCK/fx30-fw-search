# wildcard FX30 menu insertion - key findings (2026-12-09)

## Menu table format (fully decoded, file offsets in appFw.so 6.01)
- Table starts ~file 0x3d17ec8 (RW segment, vaddr=off+0x10000)
- 17 groups, contiguous: [hdr 16B {u32 type, u32 meta_ptr, u32 count, u32 zero}] + count x 24B slots + spare zero slots
- EVERY group capacity = 20 slots total (cnt+spare=20)
- slot = 24B {gid u64, sdesc u64, nsdesc u64}
- cnt=2 group @file 0x3d1bcc0 type=4: gids {0xd0, 0xd1} = 操作カスタマイズ page44 rows (shutter-rec/zoom-ring), SETTING rows (sdesc set, nsdesc=0), spare=18
- slot0 sdesc static vaddr 0x43319c8

## Runtime (live memory, verified by scan)
- load bias example boot: 0x7f62271000 (ASLR per boot; recompute each time: live_sdesc0 - 0x43319c8)
- three copies of table in RAM: 2 file-image (unrelocated) + 1 live relocated - pick hit where sdesc > 0x100000000
- insertion experiment wrote: slot2 {gid 0x700, sdesc=clone_va, 0}, hdr count 2->3, desc clone (0x98B template copied VERBATIM from live relocated desc of slot0) into spare area at file-off-equivalent 0x3d1bd30 (runtime va = bias + 0x3d1bd30 + 0x10000)
- writes SURVIVED (firmware did not overwrite)

## Verification status
- display verification inconclusive: long-running instance display went black (power save / menu-close-black), keys unreliable
- open question: does rendering require tree registration / id-table entry for gid? (0x700 arbitrary, not in id table)
- next: fresh boot + insert during settle + bootseq lands page44 directly

## Tools (WSL /root + qemu/workspace copies)
- wscan3.py pid: scan all copies of cnt=2 group
- winsert.py pid: full insertion (scan+bias+clone+write+verify)
- wverify.py: check insertion survival
- 27-key bootseq in fx30-start-wild.sh lands page 44/56 操作カスタマイズ

## references
- wildcard authoritative impl: reference/wildcard/src/a6700_og_menu_ram.c (install_og_menu_ui line 2376)
- a6700 insertion ten steps in git history commit 93d16c7~ pilot/docs/menu-insertion-mechanism.md

## ROUND 2 decisive experiments (2026-12-09 late)

- boot ASLR seems disabled: same bias 0x7f62271000 across reboots, same live addrs
- insertion wrote fine on fresh boot (slot2, count 2->3)
- pagination DOES follow hdr count live: count=3 -> page total 57 (was 56); count=1 -> back to 44/56
- BUT row rendering NEVER follows: 2 rows rendered regardless of count, regardless of slot2 content
- even with REAL gid 0xd2 + REAL desc 0x7f6659ece0 in slot2 -> still 2 rows
- CONCLUSION: page row list is a SEPARATE runtime structure built at menu init; the menu table hdr+slots only drive pagination/enumeration
- no external {gid u64, desc u64} tree exists (scan for d0+sdesc0 pair: only hit = table slot itself)
- meta field 0x2006447 in hdr points into RX CODE not data - meaning unclear
- NEXT: scanning for co-occurrence of desc0/desc1 pointers (the real per-page row list structure)
- live table phys this boot: group hdr 0x501f4ccc0, slot2 at +16+2*24
- live full table dump decoded 23 groups w/ all gids+descs (see wdump.py output in session)

## ROUND 3 - flat array discovery + qemu death (2026-12-09 final)

### FLAT ARRAY = gid-indexed global lookup (user-confirmed direction)
- phys 0x5008fc490 region = flat array of desc pointers INDEXED BY GID
- array[gid] at base+gid*8, base = 0x5008fbe10 (this boot; ASLR off = stable across boots?)
- verified: array[0xc9]=0x7f665a2888, array[0xd0]=0x7f665a29c8, array[0xd1]=0x7f665d9620 matching table descs
- non-zero entries exist for gids NOT in any menu group (0xcd-0xcf) = global id lookup, not just menu rows
- holes (zero entries) = undefined gids

### negative results (all with LEFT/RIGHT re-render only)
- slot2 real gid 0xd2 + real desc -> no row3
- array[0xd1] pointer swap to desc(0x96) -> row2 content unchanged
- idlist {190,16e,4ba..} swap -> no effect (those hits were file-cache copies w/ "menudata" string nearby)
- HYPOTHESIS: page rendering caches resolved descs at first render; LEFT/RIGHT only redraws. NEED FULL MENU EXIT/REENTER (MENU close+open) to rebuild. This test was never completed!

### correct insertion theory (untested)
1. write clone desc bytes to spare memory
2. array[NEWGID] = clone desc va  (flat array lookup)
3. table slot2 = {NEWGID, clone_va, 0} + hdr count 3
4. FULL MENU EXIT AND REENTER to force page rebuild
- NEWGID must be within array bounds (0x700*8=0x3800 past base - need to verify array size; safer: reuse a hole gid)

### qemu died after idlist writes (writing file-cache pages or wrong phys) - expect crashes
### pilot-fx30 official repo re-added as a submodule (now `pilot/upstream`)
- architecture: minimal boot hook in firmware, everything else on SD /pilot/ (modules.json manifest, pilot.so framework, modules as .so)
- menu insertion proper impl = modules/menu_ui/pilot_menu_ui.c (a6700-only, needs sdk/pilot_target_fx30_fw601.h port)
- FX30 island dlopens /usr/lib/pilot_fx30.so (validated in QEMU earlier)
- user direction: firmware injection + SD card JSON driven modules for menu

## ROUND 4 - real framework + module loading (2026-12-09 late)

### user provided REAL binaries (drop at E:\ root, copied to WSL /root/)
- pilot_fx30.so = real Pilot framework v0.2.0 FX30 build (exports pilot_fx30_get_api/v1_on_mount/v1_marker, GLIBC max 2.17 safe)
- pilot_menu_ui_fx30.so = menu_ui module FX30 port (HAS FX30-specific impl: g_fx30_nonsetting_array 64KB buffer, install_pilot_menu_ui fxns, full validation chain)
- module LACKS pilot_module_model_fx30 symbol (framework string present) - possible silent skip cause, unverified

### FSYS_FILE_TRACE in console.log = decisive evidence channel (file-media-config.so preload shim)
- drive letter is A: (mount /nondev/rm3 file-backed media backed by /image_mmca copied from simulation/ui-card.fat)
- framework chain observed: Mkdir /pilot -> open disable -> create log.txt OK -> open modules.json

### FAT image pitfalls (SOLVED iteratively)
- original ui-card.fat was FAT16 - irrelevant, same error on FAT32
- ROOT CAUSE 1: ".json" = 4-char extension - NOT 8.3 clean! Linux writes LFN entries + mangled SFN MODULE~1JSO. QEMU file-media backend CANNOT resolve. Camera ecosystem is all-8.3 (DSC00001.ARW)
- FIX 1: patched framework binary string "modules.json"->"modules.jsn" (pilot_fx30_patched.so), card uses clean 8.3 names (MODULES.JSN, MENUUI.SO uppercase-written to avoid LFN)
- RESULT: modules.jsn opened successfully!
- ROOT CAUSE 2: modules go DIRECTLY in /pilot/ not /pilot/modules/ (trace showed A:/pilot/menuui.so access)
- ROOT CAUSE 3: modules.json format = OBJECT MAP not array: {"modules":{"menuui.so":true}} (from gui/src-tauri/sdcard.rs - authoritative)
- array format guess {"modules":["menuui.so"]} gets silently rejected

### open questions
- does module init run now? (pilot_module_init has api version checks cmp#0x1/cmp#0x57)
- model symbol absence effect unknown
- where does menu_ui insert visually (maybe not page44!)

## ROUND 5 critical reasoning (2026-12-09 end of session)

### json format confirmed (gui/src-tauri/sdcard.rs authoritative)
{"modules":{"<filename.so>":true}} - OBJECT MAP, values are enable booleans

### KEY THEORY (untested): filename case mismatch
- framework ENUMERATES /pilot/ dir for .so files (proven: boot A accessed menuui.so even when json named pilot_menu_ui.so)
- QEMU file-media backend reports FAT raw names = UPPERCASE "MENUUI.SO"
- json key "menuui.so" lowercase != enum result "MENUUI.SO" -> treated as DISABLED/unlisted -> never loaded
- NEXT EXPERIMENT: json key uppercase {"modules":{"MENUUI.SO":true}}

### evidence channels ranked
1. FSYS_FILE_TRACE in console.log - RELIABLE, cheap, use this first
2. memory oracle scanning - works but scan scripts need correct VMA detection (largest rw vma >1GB, NO early break)
3. SHX serial shell - VERY slow, dangerous (128MB grep killed qemu via memory pressure), avoid large outputs
4. sh-out.txt files accumulate across boots - CHECK TIMESTAMPS, stale outputs mislead (PILOT_FX30_STUB_ALIVE red herring)

### QEMU stability
- guest-side grep of /image_mmca killed qemu (memory pressure) - never scan big files in guest
- instance died at ~19GB used of 27GB

### next boot checklist
1. wsl full restart (rule 0)
2. json uppercase key in ui-card.fat /PILOT/MODULES.JSN
3. repack cpio, boot, wait for 27-key seq
4. read FSYS trace: expect A:/pilot/MENUUI.SO open + reads
5. check frames for Pilot menu entry (may be on ANY page - scan all pages or check memory table)
6. if loaded but no menu: module init validation failing - need module log (tmp_wbshd/pilot/modules/)

## ROUND 5 results (2026-12-09 final)

### experiment: uppercase json key {"modules":{"MENUUI.SO":true}} - NEGATIVE
- no menuui.so/MENUUI.SO open attempt in FSYS trace, same as lowercase object format
- ONLY boot A (array format {"modules":["pilot_menu_ui.so"]}) ever triggered menuui.so open!

### PARADOX (central open question)
- array format (invalid per gui) -> module file open attempted
- object format (valid per gui, upper/lowercase) -> NO open attempt
- hypothesis A: framework parser is custom/primitive, expects neither - array accidental hit
- hypothesis B: parse failure fallback = enumerate+try-load all .so; valid json with no matching key = load nothing
- hypothesis C: key must be exact enum-reported name (unknown normalization)
- DECISIVE NEXT STEP: static RE of framework module loader (binary only 51KB, strings at 0x72b8-0x7a68 region reference the logic)

### memory scan intelligence (contamination warning!)
- guest RAM pages retain STALE data from dead previous qemu processes (host page reuse) - multiple json versions ghosts
- PILOT_GATE=open reason=disable_marker_absent confirmed in runtime memory
- new framework strings revealed: "json not found; no modules loaded", "Pilot module staging failed status=%d", staging limit 2MiB/module 8MiB total, staging dest /tmp_wbshd/pilot/modules/%s
- framework log format: "%s Pilot startup: Fsys mount succeeded on drive %c (mount_flags=%u, optional_features=enabled...)"
- NO substituted "on drive A" log line found = mount success log possibly never written OR hit-limit artifact (camera UI Indonesian text floods "drive A" needle)

### boot artifact paths (WSL)
- framework: /root/pilot_fx30.so (orig) /root/pilot_fx30_patched.so (modules.jsn patch) - deployed copy in menu-root/usr/lib/pilot_fx30.so = patched (sha 166d0afc...)
- module: /root/pilot_menu_ui_fx30.so -> card image /PILOT/MENUUI.SO
- scanners: /root/memscan4.py (multi-needle, VMA>1GB detection WORKS), /root/logdump.py, /root/modscan.py
- SHX injection: write file "SHX:<hex>" to /tmp/navq/<nsec> -> output /root/sh-out.txt (SLOW, avoid big output)

### instance state at session end
- wildK1170035 booted healthy, 27-key seq done, sitting at menu page 44
- qemu pid fresh, memory scan infrastructure verified working

## ROUND 6 - static RE breakthroughs (2026-12-09)

### json format SOLVED by disassembly (pilot_load_modules @0x6010 size 4256)
- json_expect (@0x5df0) = primitive whitespace-skip single-char matcher
- expected char sequence: { " : [ " ] } = ARRAY FORMAT {"modules":["name.so"]}
- gui object format {"modules":{"x.so":true}} is for OFFICIAL pilot, NOT this fx30 custom build
- array format confirmed working: menuui.so open result=0 in FSYS trace

### framework internals (symbols NOT stripped!)
- pilot_load_modules flow: parse json -> for each entry open %c:/pilot/%s -> stage to /tmp_wbshd/pilot/modules/ (posix, INVISIBLE to FSYS trace!) -> dlopen -> dlsym checks -> init
- module file copies found in memory = staging WORKS even when no visible trace activity

### ROOT CAUSE CANDIDATE: model symbol check
- @65ac dlopen(handle, 0x102)
- @65b8-65c4 dlsym(handle, "pilot_module_model_fx30")  [str @0x7c98]
- @65c8 cbz x0, 6b98 -> if symbol ABSENT jump to skip path (6b98 = mismatch log + skip)
- module pilot_menu_ui_fx30.so LACKS pilot_module_model_fx30 in .dynsym (only exports pilot_module_init + pilot_ui_*_v1)
- FIX PATCH: framework @0x65c8 cbz->nop (bytes 802e00b4 -> 1f2003d5), vaddr==file offset for text segment
- patched framework: /root/pilot_fx30_patched2.so deployed to menu-root/usr/lib/pilot_fx30.so

### module binary patches (8.3 violations)
- original size 65176, EQUAL-LENGTH patch required (first attempt corrupted by slice length mismatch +2 bytes!)
- correct patch: "json"->"jsn\0" (4 bytes each) at: modules.json@0x9ada+8, config.json@0x9b59+7
- patched module: /root/pilot_menu_ui_patched.so -> card /PILOT/MENUUI.SO
- module WRITES modules.jsn too (PILOT_UI_ERR modules.json write failed + [_ON]/[OFF] toggle strings) = module manager feature

### key strings in module rodata
- "Pilot Version", "Language", title/description/desc = full menu system
- PILOT_UI_ERR chain: list cursor / unexpected table GOT / desc read / menu table read / custom group mismatch / layout read / fx30 nonsetting array read / fx30 nonsetting GOT patch / page GOT patch / setString GOT patch

## ROUND 7 - module INIT CONFIRMED RUNNING + new mystery (2026-12-09 final)

### confirmed working (wildN1172923 boot)
- model-check bypass patch WORKS: framework @0x65c8 cbz->nop deployed
- module init EXECUTED - evidence chain in FSYS trace:
  Mkdir A:/pilot/modules OK + Mkdir modules/menuui OK + Mkdir modules/menu_ui OK
  config open attempts: pilot_menu_ui/config.txt (fails 8.3 violation 0x80000041), menuui.so/config.jsn, menuui/config.jsn (both 0x80000051 absent=optional fine)
- im.elf ALIVE (pidof=230 via SHX) - no crash

### NEW BLOCKER: first-boot language screen + dead keys
- camera shows native 言語 selection screen FROM BOOT START (frame-003 already)
- ALL key injections fail rc 1 from the very first key (compare: wildM2/wildL1 unpatched-framework boots = rc 0)
- DOWN does not move highlight - keys truly dead
- HYPOTHESES:
  A) module input hooks (btn_right etc GOT patches) shadow the fx30-input injection chain
  B) module triggers genuine first-boot/reset state whose input path differs
  C) language screen is module's own first-run wizard (has Language feature + custom input)
- previous successful boots did NOT have this screen with same card = NOT a database issue
- 27-key navseq useless until keys work again

### for next session
- deploy chain verified working: patch framework+module -> menu-root + card image -> repack cpio -> fx30-start-wild.sh
- binaries: /root/pilot_fx30_patched2.so (fw, modules.jsn+modelcheck-nop), /root/pilot_menu_ui_patched.so (module, json->jsn x2)
- json format: {"modules":["menuui.so"]} array CONFIRMED by disassembly+trace
- NEED: read module runtime log (tmp_wbshd/pilot/modules/*/module.log in guest memory) - scan needles failed so far, try scanning for newline-rich small regions or SHX cat if posix path exists in guest
- NEED: understand rc1 - check navdriver press() impl vs fx30-input guest daemon state
- MAYBE: module config.txt/config.jsn optional but pilot_menu_ui dir is 8.3 violation (13 chars) - if needed use short dir name

## ROUND 8 - bisect conclusive + database hang (2026-12-09)

### BISECT RESULT (definitive)
- wildQ1: patched2 framework + NO module on card -> NORMAL boot, keys rc 0, menu reached 44/56, no language screen
- wildN1/wildP1/wildR1: patched2 framework + module -> boot anomalies
- CONCLUSION: module init is the sole cause of all boot anomalies

### symptom progression with module active
1. boot hangs at "管理ファイル準備中" (database preparation, progress bar full but never completes) - wildR1
2. OR reaches first-boot language screen (wildN1) - variance/timing dependent
3. key injection dead rc 1 = /tmp/fx30-key.request never consumed (consumer thread lives inside im.elf via menu-observe.so preload, NOT a separate process)
4. im.elf alive, SHX shell works fine throughout

### hypothesis for hang
- framework card-log worker writes log.txt/fuse.log CONTINUOUSLY to card (FSYS trace: repeated opens handles 41/e1/121/141...)
- camera database initialization runs on SAME card concurrently -> contention/serialization breakdown in file-media backend or Fsys
- OR module config operations interfere with db init

### critical untried evidence channel
- SHX cat /tmp_wbshd/pilot/pilot-runtime.log and /tmp_wbshd/pilot/modules/*/module.log - posix tmpfs, shell-readable regardless of key state!
- blocked only because navq jammed with 27x 5s-timeout keys - next boot use SHORTER navseq or queue SHX first
- navdriver press(): writes key.request, waits consumption 5s -> each failed key costs ~10s

### next session priorities
1. boot with module, skip/shorten key sequence, SHX read pilot logs FIRST - decisive module internal state
2. if log shows insert success: problem is only display/input; if PILOT_UI_ERR chain: address constants wrong for our fw build
3. test whether database-hang resolves by waiting longer (emulation is slow) or needs framework log throttling

## ROUND 8.5 - user intel on module design (authoritative)

two .so are "Experimental ILME-FX30 pre-release":
- module inserts into **Group 0x31** (NOT 操作カスタマイズ 0xd0/0xd1 - we watched wrong page all along!)
- gid 0x277 = list row, gid 0x1C3 = detail row
- module hooks BUTTON NAVIGATION - key injection death is EXPECTED side effect, not failure!
- LiveView text widget disabled

### verification strategy pivot
- keys useless with module active -> VERIFY BY MEMORY SCAN for gids 0x277/0x1c3 in live menu table
- boot WITHOUT 27-key sequence (avoids navq timeout jam, frees SHX channel for log reading)
- then SHX cat pilot logs early

## ROUND 9 - UNIFIED THEORY (2026-12-09 final, strongest evidence)

### SMOKING GUN: pilot-runtime.log via SHX (first successful read!)
```
pilot.so constructor entered
pilot_worker started
(EOF - 50 bytes total, nothing more EVER)
```
- /tmp_wbshd/pilot/ contains ONLY pilot-runtime.log - NO modules/ staging dir
- NO module logs exist
- yet FSYS trace shows full open chain succeeding (modules.jsn, menuui.so handle=61)

### UNIFIED THEORY: worker stuck in Fsys READ of multi-cluster file
- trace shim only logs Open/Mkdir/Seek/Write/GetFreeSpace - NOT reads
- framework opens menuui.so OK (handle 61) then READS it for staging - NEVER completes
- small files work: modules.jsn (39B = 1 cluster) parses fine
- module = 65176B spanning MANY clusters - QEMU file-media backend likely has broken/incomplete FAT cluster-chain following
- worker thread blocked in read -> holds Fsys serialization -> camera database init queued behind forever -> 管理ファイル準備中 hang -> unified explanation for ALL symptoms
- boot-to-boot variance (sometimes reaching language screen) = race between worker stuck-state and camera init

### exFAT dead end in QEMU
- exfat image: GetFreeSpace fails 0x80000040 everywhere, mount never happens
- backend is simplified FAT-only implementation (confirmed by 8.3/LFN limitation - real Sony Fsys would handle LFN)
- official "must use exFAT" applies to real hardware only
- backup of fat32 image: /root/ui-card-fat32-backup.img

### NEXT SESSION decisive experiments (in priority order)
1. TEST cluster-chain theory: write module file CONTIGUOUSLY in FAT image (fresh image, copy module FIRST before any other file -> contiguous allocation), or pad/split
2. alternative test: pre-stage the module in rootfs /tmpwbshd-equivalent? or test if a small test .so (< 1 cluster, ~4KB) loads - if yes cluster theory confirmed
3. read fuse.log content on card via SHX strings extraction of /image_mmca region (dd small windows, NOT full grep)
4. if cluster theory confirmed: solution = re-order image creation so MENUUI.SO is first contiguous file, or investigate backend chain-following requirements

## ROUND 10 - SLOW-NOT-STUCK CONFIRMED (2026-12-09)

### decisive evidence
- /tmp_wbshd/pilot/modules/menuui.so STAGING EXISTS (SHX ls) - chain works end-to-end, just SLOW
- previous "stuck worker" theory WRONG - we simply probed too early
- emulation speed makes every stage minutes-long
- contiguous-cluster copy unnecessary (same behavior either way)

### revised understanding
- runtime log frozen at 50 bytes is NORMAL - detailed logs go to card log.txt not tmpfs runtime log
- chain: json parse OK -> open OK -> read (minutes) -> staging -> dlopen -> model nop -> init
- language screen appearance = timing side effect of slowed boot (seed-date-clock races)
- keys rc1 = input chain interference from module hooks OR wizard state input path difference

### boot/test discipline (user directives)
- EVERY test from zero: full wsl shutdown + fresh boot, never reuse instances
- nokey boot variant: /root/fx30-start-nokey.sh (empty bootseq), settle param $2 (use 0)
- exfat impossible in QEMU backend (fat-only simplified impl)

### current state
- wildW1 booting fresh, probing staging/init at T+6min
- NEXT: if init logs appear, verify insertion by memory scan gid 0x277/0x1c3 (keys unusable)
- card build script: /root/mkcard.sh (fat32, module first)

## ROUND 11 - INSERTION CONFIRMED (2026-12-09)

### decisive proof chain
1. gidscan.py found u64LE 0x277 in live memory at multiple addresses (0x7c8cce3cb450 etc)
2. context pattern: repeating records {02040000, gid, pad, ptr} with 0x277 among other gids = runtime id registration table
3. CRITICAL: 0x277 does NOT exist anywhere in module binary (built as code immediate mov w4,#0x277) - therefore ALL memory hits are runtime-constructed, not binary copies
4. init chain fully executed (FSYS trace: mkdir chain, config probes, modules.jsn re-read for module list feature)

### VERDICT: pilot_menu_ui insertion into Group 0x31 runtime structures SUCCESSFUL in QEMU
- remaining unverified: visual confirmation (needs working key navigation past first-boot wizard)
- key injection broken when module active - separate problem (module button hooks vs menu-observe chain)

### user decisions
- dumps/md nothing deleted, organized only (dumps/ sorted into frames/pdt/scripts/misc)
- exfat QEMU: theoretical sparse-image trick exists but deprioritized - fat32 proven sufficient
- every test must boot from zero (user directive)

## ROUND 12 - OFFICIAL LOG CONFIRMATION + FAST EXTRACTION PIPELINE (2026-12-09)

### DEFINITIVE PROOF — module log.txt extracted from virtual SD card:
```
Pilot startup: Fsys mount succeeded on drive A (mount_flags=0, optional_features=enabled, gate=open)
Pilot modules.json loaded count=1
name=menuui.so Pilot module loading index=1/1 path=/tmp_wbshd/pilot/modules/menuui.so
1970-01-01T00:00:12Z PILOT_UI_READY group=0x535 list=0x293 detail=0x1c3 nav=lifecycle-v1 focus=typed-layout-v2 lv=text-widget-v5
1970-01-01T00:00:12Z name=menuui.so Pilot module initialized index=1/1 status=0
PILOT_FUSE state=COMPLETE package=7A91C65EAF02ACB3
```
- NOTE: runtime ids (group=0x535 list=0x293) differ from release-notes (0x31/0x277) — likely dynamic or build-variant; detail=0x1c3 matches
- MODULES dir contains MENUUI + MENU_UI subdirs

### fast extraction pipeline (answers "speedup guest->WSL")
channel: SHX hex-encoded probe -> guest `dd skip=X count=N | gzip` -> serial -> ONLCR reversal -> FAT32 parse
- serial carries binary fine BUT tty ONLCR corrupts \n -> \r\n; reversal is deterministic (\r followed by \n = delete \r), verified by gzip CRC
- key trick: FAT table from one full capture lets you compute exact dd skip/count windows later - transfers shrink to <1KB compressed
- guest busybox lacks: head tail wc strings od hexdump base64 stty gzip-HAS dd cat ls echo printf
- SHX protocol: queue file content must be `SHX:` + hex(command); $variables get eaten in transit - no shell loops with vars
- tool: qemu/kit/overlay/tools/extract-mmca.py

### remaining
- visual confirmation still blocked (key injection broken when module active)
- card layout: LOG.TXT fragmented (clusters 133 + 19029) - camera PRIVATE allocations push pilot files high

## round12-13 突破（2026-12-09 晚）
- SHX协议：/tmp/navq 文件内容必须是 SHX: + hex编码命令，裸文本被静默忽略
- 高速通道完全打通：guest dd if=/image_mmca of=/dev/mem bs=1M seek=16642 到
  memrsv phys 0x410200000，host 直接读 /proc/qemu-pid/mem，
  线性映射 vma_offset = phys - 0x40000000。128MB 全卡 dump 0.2秒。
  双向可用（host写mem 然后 guest dd回卡 = 活体改卡）
- ONLCR 串口腐蚀可逆（CRLF 修复），gzip CRC 验证通过
- 播种卡机制成立：DATABASE.BIN 以 flag=0x3 打开（已有）而非 0x7（创建），
  boot 几分钟到向导（原25分钟+）。备份 /root/card-seeded-backup.img 及
  Windows侧 dumps/card-seeded-backup.img.gz
- 数据库卡死真相：不是死锁是慢（无模块boot25分钟也到主界面）
- 官方日志实锤模块成功：PILOT_UI_READY group=0x535 list=0x293 detail=0x1c3
  module initialized status=0 PILOT_FUSE state=COMPLETE（运行时ID动态分配，
  非release notes的0x31/0x277）
- 新问题：带pilot模块时向导日期格式确认后出 システムエラー 不消除。
  对照实验（无模块卡 nopil boot）进行中
- settle 限制：用户要求不超过60s

## round14 关键发现：官方 patch.json 有两个补丁，我们漏了 CP 侧！
- `pilot/upstream/targets/fx30/patch.json` 的 cp 段：cpapp-b.bin 补丁
  fx30-cp-uipc-v4 = receiver-hook @3510274 + uipc-v4-handler @10950576（Thumb代码）
- CP 是相机协处理器，UIPC 是 AP<->CP 核间通信。pilot 框架需要 CP 侧 handler
- 原 cpapp-b.bin sha256=2877ba56332e9157... 补丁后 fc4cda0ea998e3f8...（官方值验证一致）
- 已于 cpatch boot 应用。假设：之前向导期 システムエラー 可能是 pilot 框架
  与 CP 通信无 handler 所致——待验证
- cpapp-b.bin 位置：menu-root/cp/cpapp-b.bin（重打包 cpio 前必须确认补丁在位）
- 用户确认的跳过向导序列：ENTER,ENTER,ENTER,DOWN,ENTER（30秒间隔后执行）

## round15 决定性现场（manual201655 boot, cp补丁+pilot）
- 用户手动逐键过向导：语言→creators→日期格式→区域日期时间确认对话框
- 按下确认ENTER后：按键消费链死亡（全部rc1），console出现消息风暴——
  tid=321 对 dest=0x8280074d 重复狂发 bytes=96 同一消息（tight loop, CPU 110%）
- cp补丁改变了失败模式：系统错误→消息风暴活锁。CP通信通了但交互不收敛
- 对照仍成立：无pilot boot 用户手动过向导到主界面成功（设置写入OK）
- 未解：pilot框架+设置写入路径冲突的活锁根因。
  嫌疑1: pilot nav/lifecycle钩子拦截了设置写入完成事件
  嫌疑2: cp uipc handler 版本/协议与 6.01 固件不匹配（patch.json firmware=unknown!）
- 关键线索：patch.json target firmware 字段是 unknown——官方可能开发自
  其他固件版本，fx30 6.01 的 CP 协议可能不同
- 下一步候选：1) 备份种子方案（跳过向导彻底绕开写入路径）
  2) 分析 pilot_fx30.so 的 uipc 使用 3) 上游仓库找 cp 补丁的固件版本线索

## round16 交接状态（2026-12-09 深夜，新会话续接）
- 当前 boot: r1205337 或之后重启的实例，pilot卡+cp补丁+部分种子全在位
- 卡在 Creators App 配对流程：「カメラで設定する」需要 DELETE(垃圾桶)键触发
  （底部栏垃圾桶图标），MENU=返回 DOWN无效
- DELETE 不在 fx30-input.c 白名单。白名单机制：nav_keys={0x1ab,0x1ac,0x3,0x30,
  0x15,0x1af} + 0x7095(Fn)。ENTER=0x1ac。navdriver 支持 RAW:<hexcode> 注入任意键码
- 下一步核心任务：找到 Sony raw DELETE 键码（appFw raw表 +0x2f9d320 附近，
  UIBIZ_KEY_TACT_DELETE 或类似），加进 key_mask 白名单重编译 fx30-input，或先试 RAW: 注入
- 备选：真机 FX30 的删除键与 Fn 共用? 先试 RAW 注入 0x7095 看反应
- 备份种子部分生效（语言页已跳过），根因分析见 UIPC-ANALYSIS.md：
  menuui 是 a6700 模块硬编码 offset 在 FX30 全错——即使过了向导菜单导航仍可能异常
- 重要工具：host直读 /proc/qemu-pid/mem (vma_off=phys-0x40000000)；
  memrsv backup 区在 0x404000000；/root/Backup-wizard-complete.bin 已生成

## round17 双突破：DELETE 可用 + Pilot 菜单画面出现（2026-12-09 深夜）

### DELETE 输入链已打通
- appFw raw 键表解析结果：`UIBIZ_KEY_TACT_DELETE` 枚举序号为 `0x1e`，
  对应物理 raw key `0x1f1`；`0x1f1` 同时是 PLAY/DELETE 复用键。
- `guest/ui/fx30-input.c` 白名单已放行 `0x1f1`（`key_mask()` 返回 bit10），
  navdriver 增加 `DELETE=0x1f1`，keypad 用 `t/T` 发送 DELETE。
- 已验证 bootseq：`ENTER,DELETE,MENU,UP`
  - ENTER：过初始确认
  - DELETE：跳过 Creators' App 配对页
  - MENU：进菜单
  - UP：归一到 44/56「操作カスタマイズ」
- 用户明确确认：**不要**在这四键后接旧版 10 键导航；旧序列属于另一菜单上下文，
  串接会弄巧成拙。

### QEMU 稳定性修复（测试环境专用）
- 两次全新 boot 都在 bootseq 前崩进 exception monitor：
  `/usr/bin/get_finger_print.sh` 触发 guest kernel `mm/slab.c:2984` BUG。
- 该脚本只做 SSH host-key fingerprint，和菜单/Pilot 无关。
- QEMU 测试镜像内已把它替换为 `#!/bin/sh; exit 0`（原文件备份为
  `get_finger_print.sh.orig`），随后 `vtpl3222233` 正常完成 bootseq。
- 这只是 QEMU 实验环境稳定化，不是固件功能补丁。

### Pilot 菜单渲染根因与修复
1. **插入位置错误**：menuui 原二进制把 row `0x535` 插入 FX30 menu-table
   slot102/group `0x31`（触摸操作），不是 slot100/group `0x2f`
   （操作カスタマイズ）。live memory 已见过 clone table 但 44/56 不显示。
   - 修复后 clone table 目标：`group=0x2f,count=13,row12=[0x535,0,desc]`
   - 二进制 patching：count offset `#1584→#592`，stock count `10→11`
     改为 `12→13`，row write offsets `#18216/#18224/#18232` 改为
     `#17272/#17280/#17288`
2. **父行模板错误**：slot100 修正后插入成功但画面仍无 row。原模板
   `0x43a8180` 只在空 slot85/group `0x1dd` 被引用，不是可见的
   操作自定义分支行；复制它会带上不适配的布局/状态字段。
   - 改为 `0x43c1ef0`：slot100 row1 / row id `0x27a` 的原生可见
     Custom Key 分支行模板
   - 二进制 immediate：`0x86ac/0x86b0` 从 `0x43a8180` 改为 `0x43c1ef0`
3. 最终模块：`pilot/binaries/pilot_menu_ui_fx30_slot100_vistpl.so`
   sha256 `f6aac5bc19417a4f915accd83e0b991e3454bd03b40ec3fd66508a100b4c17fa`

### 视觉确认
- 实例：`menu-runs/vtpl3222233`
- bootseq：`ENTER,DELETE,MENU,UP`，全部 `rc 0`
- 画面：44/56「操作カスタマイズ」第三行出现红色高亮 `Pilot`
- 证据图：[Pilot 入口抓帧](pilot-menu-visible-vtpl3222233.png)

### 当前边界
- 这里确认的是 **Pilot 菜单入口渲染成功**；点击进入后的 list/detail 页面、
  模块开关交互、真机部署仍待验证。
- 每次新 QEMU boot 仍必须先完整重启 WSL；只读内存扫描不算新 boot。

## Pilot confirm stalls before the list opens (2026-12-10)

See [Pilot submenu investigation](../../qemu-submenu-investigation.md).
