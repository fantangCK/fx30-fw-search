/* pilot_raw — FX30 RAW File Type menu exposure (three-slot v2 profile).
 *
 * Runtime equivalent of the QEMU-verified static patch in
 * tools/patch_appfw_rawmenu.py / docs/12-rawmenu-v2-success.md:
 * fifteen product-gate bytes are flipped 00 -> 01 in the loaded appFw.so
 * image through the framework's verified memory_patch API.
 *
 * Sony mounts the RAW menu through a mutually exclusive state machine:
 * runtime state != 3 uses slot 0x387, state == 3 uses slots 0x38d/0x393.
 * Patching only one slot leaves the menu invisible in the other branch,
 * so all three slots are covered.
 *
 * Runtime VAs (FX30 6.01): RX file==va; RW menu records va=file+0x10000.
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
        log_line(api, "raw: err=no_appfw_base");
        return PILOT_STATUS_SYSTEM;
    }

    static const uint8_t zero = 0x00u;
    static const uint8_t one = 0x01u;
    const size_t count = sizeof(kGatesRaw) / sizeof(kGatesRaw[0]);
    int patched = 0, conflicts = 0;
    char line[128];

    for (size_t i = 0; i < count; ++i) {
        PilotStatus st = api->memory_patch(base + kGatesRaw[i].address, &zero, &one, 1);
        if (st == PILOT_STATUS_OK) {
            ++patched;
        } else {
            int n = snprintf(line, sizeof(line),
                             "raw: gate %s status %d",
                             kGatesRaw[i].name, (int)st);
            if (n > 0) log_line(api, line);
            if (st == PILOT_STATUS_CONFLICT)
                ++conflicts;
        }
    }

    int n = snprintf(line, sizeof(line),
                     "raw: patched %d/%d gates (conflicts %d)",
                     patched, (int)count, conflicts);
    if (n > 0) log_line(api, line);

    /* Conflicts mean a gate was already non-zero (e.g. statically patched
     * firmware): treat as already-enabled. Only hard failures count here. */
    if (patched + conflicts == 0)
        return PILOT_STATUS_SYSTEM;
    return PILOT_STATUS_OK;
}
