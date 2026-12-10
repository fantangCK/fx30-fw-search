/* pilot_burst — FX30 continuous-drive speed submenu exposure.
 *
 * Runtime equivalent of the QEMU-verified static patch profile
 * qemu/workspace/fx30-qemu/tools/patch-appfw-burst.py (burst-v7):
 * seven product-gate bytes are flipped 00 -> 01 in the loaded appFw.so
 * image through the framework's verified memory_patch API.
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
        log_line(api, "burst: err=no_appfw_base");
        return PILOT_STATUS_SYSTEM;
    }

    static const uint8_t zero = 0x00u;
    static const uint8_t one = 0x01u;
    const size_t count = sizeof(kGatesBurst) / sizeof(kGatesBurst[0]);
    int patched = 0, conflicts = 0;
    char line[128];

    for (size_t i = 0; i < count; ++i) {
        PilotStatus st = api->memory_patch(base + kGatesBurst[i].address, &zero, &one, 1);
        if (st == PILOT_STATUS_OK) {
            ++patched;
        } else {
            int n = snprintf(line, sizeof(line),
                             "burst: gate %s status %d",
                             kGatesBurst[i].name, (int)st);
            if (n > 0) log_line(api, line);
            if (st == PILOT_STATUS_CONFLICT)
                ++conflicts;
        }
    }

    int n = snprintf(line, sizeof(line),
                     "burst: patched %d/%d gates (conflicts %d)",
                     patched, (int)count, conflicts);
    if (n > 0) log_line(api, line);

    /* Conflicts mean a gate was already non-zero (e.g. statically patched
     * firmware): treat as already-enabled. Only hard failures count here. */
    if (patched + conflicts == 0)
        return PILOT_STATUS_SYSTEM;
    return PILOT_STATUS_OK;
}
