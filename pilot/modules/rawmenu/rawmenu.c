/* pilot rawmenu module — FX30 6.01 runtime menu unlock (skeleton v1)
 *
 * Memory-patches the SAME bytes validated in QEMU firmware patching
 * (see qemu/workspace/patch-appfw-rawmenu-v2.py + docs/12).
 * Runtime equivalent: write to im.elf process memory where appFw.so rodata
 * is mapped, instead of flashing the file. Reversible: pull SD card, gone.
 *
 * Build target: Pilot SDK module (.so loaded via /pilot/modules.json)
 * Status: skeleton — patch table complete, Pilot API wiring pending SDK port.
 */
#include <stdint.h>

/* ---- RAW File Type menu: 15 bytes, all 0->1 visibility flips ----
   Three mutually-exclusive slot groups (state machine, see docs/13):
   param 0x387 visible when state!=3; 0x38d+0x393 when state==3. */
struct byte_patch {
    uint32_t va;      /* appFw.so VA == file offset (coordinate rule verified) */
    uint8_t from;
    uint8_t to;
};

static const struct byte_patch RAWMENU_PATCHES[] = {
    /* parameter support table (one per slot) */
    { 0x37e0894, 0, 1 },   /* slot 0x387 support */
    { 0x37e089c, 0, 1 },   /* slot 0x38d support */
    { 0x37e08a4, 0, 1 },   /* slot 0x393 support */
    /* parent row visibility */
    { 0x43f687a, 0, 1 },   /* parent of 0x387 */
    { 0x43f72d2, 0, 1 },   /* parent of 0x38d */
    { 0x43f7372, 0, 1 },   /* parent of 0x393 */
    /* leaf rows: uncompressed / lossless / compressed per slot */
    { 0x43db05a, 0, 1 }, { 0x43db0f2, 0, 1 }, { 0x43db352, 0, 1 },
    { 0x43e442a, 0, 1 }, { 0x43e44c2, 0, 1 }, { 0x43e4722, 0, 1 },
    { 0x43e4852, 0, 1 }, { 0x43e48ea, 0, 1 }, { 0x43e4b4a, 0, 1 },
    /* L/M/S rows and duplicate compressed rows deliberately untouched
       (negative control + they belong to high-MP bodies) */
};

/* ---- burst/continuous menu: byte set from qemu burst patcher ----
   TODO: import exact offsets from qemu/workspace burst patch manifest
   (proven in QEMU control test, see docs/11). Same 0->1 visibility nature. */

/* module entry — Pilot SDK wiring (pilot_mod_util.h) once SDK ported:
   on load: 1. find im.elf pid, 2. for each patch: read byte at va in process
               memory, verify ==from, write ==to
            3. log to /pilot/mlog-rawmenu.txt
   no hooks needed afterwards: menu reads these constants at render time,
   so unlock is effective next time menu opens. */
#define RAWMENU_PATCH_COUNT (sizeof(RAWMENU_PATCHES) / sizeof(RAWMENU_PATCHES[0]))

/* pilot_module_model_fx30 marker requirement per models.json registry */
const char pilot_module_model_fx30[] = "rawmenu-fx30-v1";
