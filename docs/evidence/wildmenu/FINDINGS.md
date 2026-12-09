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
### pilot-fx30 official repo re-added as submodule reference/pilot-fx30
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
