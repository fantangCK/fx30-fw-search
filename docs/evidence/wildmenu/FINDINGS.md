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
