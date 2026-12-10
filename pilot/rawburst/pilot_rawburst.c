/* pilot_rawburst — FX30 RAW File Type + continuous-drive menu exposure.
 *
 * Runtime equivalent of the QEMU-verified static patch profiles in
 * tools/patch_appfw_rawmenu.py (rawmenu-v1) and
 * qemu/workspace/fx30-qemu/tools/patch-appfw-burst.py (burst-v7):
 * the same twelve product-gate bytes are flipped 00 -> 01 in the loaded
 * appFw.so image through the framework's verified memory_patch API.
 *
 * Runtime VAs (FX30 6.01, sha256 72d9136f...):
 *   LOAD0 (RX, file==va):      param support tables
 *   LOAD1 (RW, va=file+0x10000): menu record product columns
 *
 * The patch is inherently safe: memory_patch verifies each stock byte is
 * still 0x00 before writing, so a firmware mismatch degrades to a per-gate
 * CONFLICT log entry instead of a stray write.
 */

#include "pilot.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>

PILOT_DECLARE_MODULE_MODEL();

struct gate {
    uintptr_t address;
    const char *name;
};

#define FX30_PRODUCT_COLUMN 7u

/* RAW File Type menu — rawmenu-v2 three-slot profile, 15 bytes.
 * Sony mounts the RAW menu through a mutually exclusive state machine:
 * runtime state != 3 uses slot 0x387, state == 3 uses slots 0x38d/0x393.
 * Patching only 0x387 leaves the menu invisible in the state==3 branch,
 * so every slot is covered (docs/12-rawmenu-v2-success.md).
 * Runtime VAs: RX file==va; RW menu records va=file+0x10000. */
static const struct gate kGatesRaw[] = {
    { 0x37E0894u, "raw387_param_support" },     /* (0x387,0) whole-parameter support */
    { 0x440687Au, "raw387_parent_visibility" }, /* parent record +0x2B+col7          */
    { 0x43EB05Au, "raw387_leaf_uncompressed" }, /* row id 0xa +0x1B+col7             */
    { 0x43EB0F2u, "raw387_leaf_lossless" },     /* row id 0xb                        */
    { 0x43EB352u, "raw387_leaf_compressed" },   /* row id 0xf                        */
    { 0x37E089Cu, "raw38d_param_support" },     /* file 0x37e089c, RX                */
    { 0x44072D2u, "raw38d_parent_visibility" }, /* file 0x43f72d2 +0x10000           */
    { 0x43F442Au, "raw38d_leaf_uncompressed" }, /* file 0x43e442a +0x10000           */
    { 0x43F44C2u, "raw38d_leaf_lossless" },     /* file 0x43e44c2 +0x10000           */
    { 0x43F4722u, "raw38d_leaf_compressed" },   /* file 0x43e4722 +0x10000           */
    { 0x37E08A4u, "raw393_param_support" },     /* file 0x37e08a4, RX                */
    { 0x4407372u, "raw393_parent_visibility" }, /* file 0x43f7372 +0x10000           */
    { 0x43F4852u, "raw393_leaf_uncompressed" }, /* file 0x43e4852 +0x10000           */
    { 0x43F48EAu, "raw393_leaf_lossless" },     /* file 0x43e48ea +0x10000           */
    { 0x43F4B4Au, "raw393_leaf_compressed" },   /* file 0x43e4b4a +0x10000           */
};

/* Continuous drive + speed submenu — burst-v7 profile, 7 bytes.
 * Menu-record addresses are runtime VAs (static file offsets + 0x10000). */
static const struct gate kGatesBurst[] = {
    { 0x37A963Cu, "drive_product_support" },    /* drive value 1 support bit         */
    { 0x37E0CD4u, "speed_param_support" },      /* speed parameter 0x666 support     */
    { 0x4325DB2u, "continuous_row_visibility" },/* continuous row +0x1B+col7         */
    { 0x4383295u, "speed_row0_visibility" },    /* speed table value 0 +0x0E+col7    */
    { 0x43832E5u, "speed_row1_visibility" },
    { 0x4383335u, "speed_row2_visibility" },
    { 0x4383385u, "speed_row3_visibility" },
};

static void log_line(const PilotApi *api, const char *text)
{
    if (api->mlog && api->mlog->print)
        (void)api->mlog->print(api->mlog, text);
    else if (api->log && api->log->print)
        (void)api->log->print(text);
}

/* appFw.so is dlopen'd at a nonzero load bias: the framework's
 * memory_patch takes absolute runtime addresses, so every static VA
 * must be relocated. Same approach as the upstream SDK's
 * pm_find_so_base(): first r-x mapping of the library at offset 0. */
static uintptr_t find_so_base(const char *soname)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    uintptr_t base = 0;
    while (fgets(line, sizeof(line), f)) {
        unsigned long long lo = 0, hi = 0, off = 0;
        char perms[8] = {0};
        if (!strstr(line, soname)) continue;
        if (sscanf(line, "%llx-%llx %7s %llx", &lo, &hi, perms, &off) == 4 &&
            off == 0 && perms[0] == 'r') {
            base = (uintptr_t)lo;
            break;
        }
    }
    fclose(f);
    return base;
}

static int apply_gates(const PilotApi *api,
                       uintptr_t base,
                       const struct gate *gates,
                       size_t count,
                       const char *group,
                       int *conflicts)
{
    static const uint8_t zero = 0x00u;
    static const uint8_t one = 0x01u;
    int patched = 0;
    char line[128];

    for (size_t i = 0; i < count; ++i) {
        PilotStatus st = api->memory_patch(base + gates[i].address, &zero, &one, 1);
        if (st == PILOT_STATUS_OK) {
            ++patched;
        } else {
            int n = snprintf(line, sizeof(line),
                             "rawburst: %s gate %s status %d",
                             group, gates[i].name, (int)st);
            if (n > 0) log_line(api, line);
            if (st == PILOT_STATUS_CONFLICT)
                ++*conflicts;
        }
    }
    return patched;
}

__attribute__((visibility("default")))
PilotStatus pilot_module_init(const PilotApi *api)
{
    if (!api || api->abi_version < PILOT_ABI_VERSION ||
        api->struct_size < sizeof(PilotApi))
        return PILOT_STATUS_INVALID_ARGUMENT;
    if (!(api->feature_flags & PILOT_FEATURE_APPFW_MEMORY) || !api->memory_patch)
        return PILOT_STATUS_UNSUPPORTED;

    uintptr_t base = find_so_base("appFw.so");
    if (!base) {
        log_line(api, "rawburst: err=no_appfw_base");
        return PILOT_STATUS_SYSTEM;
    }

    int conflicts = 0;
    int raw = apply_gates(api, base, kGatesRaw,
                          sizeof(kGatesRaw) / sizeof(kGatesRaw[0]), "raw", &conflicts);
    int burst = apply_gates(api, base, kGatesBurst,
                            sizeof(kGatesBurst) / sizeof(kGatesBurst[0]), "burst", &conflicts);

    char line[128];
    int total = (int)(sizeof(kGatesRaw) / sizeof(kGatesRaw[0]) +
                      sizeof(kGatesBurst) / sizeof(kGatesBurst[0]));
    int n = snprintf(line, sizeof(line),
                     "rawburst: patched %d/%d gates (raw %d/15 burst %d/7, conflicts %d)",
                     raw + burst, total, raw, burst, conflicts);
    if (n > 0) log_line(api, line);

    /* Conflicts mean a gate was already non-zero (e.g. statically patched
     * firmware): treat as already-enabled. Only hard failures count here. */
    if (raw + burst + conflicts == 0)
        return PILOT_STATUS_SYSTEM;
    return PILOT_STATUS_OK;
}
