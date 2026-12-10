/* pilot_cardspeed — FX30 media transfer-rate gate bypass.
 *
 * FX30 libmpr.so contains RateCheck::GetMediaTransferRateInh().  It selects
 * a required media rate for the requested recording format, then calls the
 * small helper at libmpr+0x103c68 with:
 *   w0 = required rate, w1 = measured/media-reported rate, w2 = compare mode
 * The helper returns nonzero when the media is fast enough.  Patching that
 * helper to `mov w0,#1; ret` therefore bypasses only the media-speed
 * inhibition decision while preserving the original recording-mode dispatch,
 * logging, error return, and InhBit plumbing.
 *
 * This is intentionally a runtime patch with a full 8-byte pre-image check.
 * It does not edit the firmware or libmpr.so on disk.
 */

#define _GNU_SOURCE
#include "pilot.h"

#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <stdarg.h>

PILOT_DECLARE_MODULE_MODEL();

#define LIBMPR_RATE_HELPER_OFFSET 0x103C68u
#define LIBMPR_WAIT_ROUNDS 20u
#define LIBMPR_WAIT_USEC 50000u

static const uint8_t kHelperStock[8] = {
    /* tst w2,#0xff ; b.eq +0x10 */
    0x5f, 0x1c, 0x00, 0x72, 0x80, 0x00, 0x00, 0x54
};
static const uint8_t kHelperAlwaysFast[8] = {
    /* mov w0,#1 ; ret */
    0x20, 0x00, 0x80, 0x52, 0xc0, 0x03, 0x5f, 0xd6
};

extern int pilot_vsscanf(const char *, const char *, va_list) __asm__("vsscanf");

int __isoc23_sscanf(const char *text, const char *fmt, ...)
{
    va_list args;
    va_start(args, fmt);
    int result = pilot_vsscanf(text, fmt, args);
    va_end(args);
    return result;
}

static const PilotApi *g_api;

static void log_line(const PilotApi *api, const char *text)
{
    if (api && api->mlog && api->mlog->print)
        (void)api->mlog->print(api->mlog, text);
    else if (api && api->log && api->log->print)
        (void)api->log->print(text);
}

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

static int patch_rx8(uintptr_t address, const uint8_t *expected, const uint8_t *replacement)
{
    if (memcmp((const void *)address, expected, 8) != 0)
        return 1;

    long ps = sysconf(_SC_PAGESIZE);
    if (ps <= 0) return 2;
    uintptr_t mask = (uintptr_t)ps - 1u;
    uintptr_t page_start = address & ~mask;
    uintptr_t page_end = (address + 8u + mask) & ~mask;
    size_t length = (size_t)(page_end - page_start);

    if (mprotect((void *)page_start, length, PROT_READ | PROT_WRITE | PROT_EXEC) != 0)
        return 2;
    memcpy((void *)address, replacement, 8);
    __builtin___clear_cache((char *)address, (char *)address + 8);
    if (mprotect((void *)page_start, length, PROT_READ | PROT_EXEC) != 0)
        return 2;
    return 0;
}

static void patch_once(uintptr_t base)
{
    uintptr_t address = base + LIBMPR_RATE_HELPER_OFFSET;
    int result = patch_rx8(address, kHelperStock, kHelperAlwaysFast);
    char line[160];
    int n;

    if (result == 0)
        n = snprintf(line, sizeof(line), "cardspeed: patched libmpr rate helper");
    else if (result == 1)
        n = snprintf(line, sizeof(line), "cardspeed: conflict=helper_preimage");
    else
        n = snprintf(line, sizeof(line), "cardspeed: err=mprotect");
    if (n > 0) log_line(g_api, line);
}

__attribute__((visibility("default")))
PilotStatus pilot_module_init(const PilotApi *api)
{
    if (!api || api->abi_version < PILOT_ABI_VERSION ||
        api->struct_size < sizeof(PilotApi))
        return PILOT_STATUS_INVALID_ARGUMENT;

    g_api = api;
    for (unsigned int i = 0; i < 20; ++i) {
        uintptr_t base = find_so_base("libmpr.so");
        if (base) {
            patch_once(base);
            return PILOT_STATUS_OK;
        }
        usleep(LIBMPR_WAIT_USEC);
    }

    log_line(api, "cardspeed: err=no_libmpr");
    return PILOT_STATUS_SYSTEM;
}
