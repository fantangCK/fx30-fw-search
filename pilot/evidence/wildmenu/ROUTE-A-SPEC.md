# Route A implementation spec: rootfs-resident pilot menu insertion
(2026-12-09, user-selected route: firmware injection + rootfs modules, skip SD card)

## Architecture
1. appFw.so patched with official targets/fx30/patch.json (toolchain at `pilot/modules/qemu/patch-appfw-pilot.py` + `pilot-fx30-patch.json`)
2. island dlopens /usr/lib/pilot_fx30.so at DT_INIT time (BEFORE menu system init!)
3. pilot_fx30.so constructor performs in-memory menu insertion EARLY - before menu structures are built from table data. This sidesteps the render-cache problem entirely.
4. modules.json-equivalent config can live in rootfs /usr/lib/pilot/ if needed later

## KEY TIMING INSIGHT
host-oracle insertion failed because page render structures are built once (at menu init or first render) and LEFT/RIGHT only redraws. But a boot-time constructor inserting BEFORE menu init means whatever init reads the table will incorporate the new row from the start. This is exactly how the a6700 wildcard module works (constructor at dlopen).

## Payload design for pilot_fx30.so (extend restored stub, zero libc)
constructor tasks:
1. parse /proc/self/maps (via raw syscalls) to find appFw.so RW mapping base
2. compute live vaddrs: table hdr at static file 0x3d1bcc0 -> static va +0x10000 -> live = appfw_rw_base + (staticva - 0x3d23d38)
   - target group hdr static va 0x3d2bcc0, cnt=2 group, gids 0xd0/0xd1
3. clone slot0's setting desc (0x98 bytes) into spare slot area of same group (file region has 18 spare 24B slots = 432 bytes, enough for one 0x98 desc at tail)
4. write slot2 = {newgid, clone_va, 0}; hdr count 2->3
5. write flat array entry: array VA unknown in-process - scan appFw RW/anonymous mappings for adjacent pair {desc0_va, desc1_va} to locate array, then array[newgid] = clone_va IF newgid within bounds (check array extent by scanning for zero runs)
   NOTE: array may not exist yet at constructor time if built at menu init! Two cases:
   a) array built at menu-init FROM table -> insertion into table is enough, array auto-populates
   b) array is static/early-built -> must also write array entry (scan at constructor time; if not found, spawn thread polling for its appearance)
6. choose newgid: safest = a hole gid near existing range (e.g. 0xcd-0xcf zone had entries; scan array for a zero slot with small gid). AVOID 0x700 (may exceed array bounds)
7. evidence file /tmp/wildmenu-insert.log with each step result (PBT-style)

## validation
- boot with FX30_RAW_MENU=1 + pilot staged, 27-key seq lands page 44
- SUCCESS = third row visible (even a duplicate label of row1 = proof)
- desc clone is verbatim copy of row1 desc -> renders duplicate row1 - fine for validation
- later: customize label RID / item id fields once desc field meanings decoded

## open questions for next session
- array VA discovery method in-process (scan vs maps correlation)
- whether array exists at constructor time or is menu-init-built (decides step 5 branch)
- desc internal item-id field (clone carries row1's id 0x190 - may collide; if duplicate suppressed, must patch the id field. the idlist pattern suggested item ids 0x190/0x16e for the two rows)
- which desc field is item id: diff the two live descs (slot0/slot1) byte-by-byte - fields that differ are candidates

## files restored from git 93d16c7
- `pilot/modules/qemu/patch-appfw-pilot.py`, `pilot/modules/qemu/pilot-fx30-patch.json`
- `pilot/modules/qemu/pilot_fx30.so` (stub), `pilot/modules/qemu/fx30-start-pilot.sh`
- stub source: git show 93d16c7:pilot/tools/stub/pilot_fx30_stub.c
- build script: git show 93d16c7:pilot/tools/stub/build-stub.sh
- cross compiler in WSL: aarch64-linux-gnu-gcc present
- `pilot/upstream` submodule (official repo, a6700 menu_ui impl + porting guide)

## EXECUTION STATE (2026-12-09 end of session) - resume here
DONE:
- payload written+compiled: `pilot/modules/qemu/payload/pilot_fx30_menu.c` -> `/root/pilot_fx30.so` in WSL (68272B, aarch64 zero-libc)
  - constructor: parses /proc/self/maps for appFw rw mapping, verifies hdr type4 cnt2 gids,
    clones slot0 desc (0x98B) into spare slot10 area, writes slot2 {NEWGID 0x1cf, clone, 0}, cnt 2->3
  - evidence log: guest /tmp/wildmenu-insert.log
- patcher+json restored in WSL /root/

REMAINING STEPS (exact commands):
1. chain patch (input output args required):
   cd /root/fx30/fx30-qemu/runtime/analysis
   python3 /root/patch-appfw-pilot.py menu-root/usr/lib/appFw.so /tmp/appFw-patched.so
   cp /tmp/appFw-patched.so menu-root/usr/lib/appFw.so
   (pilot patch chains onto rawmenu-patched binary - disjoint windows, order-independent)
2. install payload: cp /root/pilot_fx30.so menu-root/usr/lib/pilot_fx30.so && chmod 755 it
3. repack cpio: use the same cpio build step as stage-ui.py does (find it: grep cpio stage-ui.py / build-ui.sh) - ui.cpio must be plain newc NOT gzip
4. boot with /root/fx30-start-wild.sh (27-key seq lands page44)
5. SUCCESS CRITERIA: page 44 shows THREE rows (third = duplicate of row1 label)
6. evidence: SHX cat /tmp/wildmenu-insert.log via serial, frames in menu-runs

IF row missing: constructor ran? check log first - if log absent, dlopen failed (check .so deps:
readelf -d, must have no NEEDED libc). If log shows E: messages, layout differs - rescan.
IF row shows: customize desc fields (label rid, item id) for real menu entry.
