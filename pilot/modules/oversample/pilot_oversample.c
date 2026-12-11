/* FX30 6.01 HD50/59.94 readout selector; manual, CP RAM only. */
#include "pilot.h"
#include "pilot_ui.h"
#include <string.h>

#ifdef __aarch64__
__asm__(".symver dlsym,dlsym@GLIBC_2.17");
#endif
PILOT_DECLARE_MODULE_MODEL();

static const PilotCpMemApi *cp;
static const uint32_t sites[] = {0xa7c2b8, 0x46bd9c};
static const unsigned char stock[] = {0x4f,0xf4,0x32,0x66,0x4f,0xf4,0x32,0x61};
static const unsigned char target[] = {0x4f,0xf4,0x02,0x66,0x4f,0xf4,0x02,0x61};

static int matches(uint32_t site, const unsigned char *expected)
{
    unsigned char bytes[sizeof(stock)];
    if (cp->read(site, bytes, sizeof(bytes)) != PILOT_STATUS_OK)
        return -1;
    return memcmp(bytes, expected, sizeof(bytes)) == 0;
}

static void change(PilotUiOption *option, void *restore)
{
    const unsigned char *from = restore ? target : stock;
    const unsigned char *to = restore ? stock : target;
    const size_t count = sizeof(sites) / sizeof(sites[0]);
    size_t before = 0, after = 0;
    for (size_t i = 0; i < count; ++i) {
        int old = matches(sites[i], from), new = matches(sites[i], to);
        if (old < 0 || new < 0) {
            option->action_text = "CP unreadable";
            return;
        }
        before += old;
        after += new;
    }
    if (after == count) {
        option->action_text = restore ? "Stock already" : "Patched already";
        return;
    }
    if (before != count) {
        option->action_text = "Unexpected CP state";
        return;
    }
    for (size_t i = 0; i < count; ++i) {
        if (cp->patch(sites[i], from, to, sizeof(stock)) == PILOT_STATUS_OK &&
            matches(sites[i], to) == 1)
            continue;
        /* A failed call may have written bytes; only reverse exact matches. */
        int clean = 1;
        for (size_t j = i + 1; j-- > 0;) {
            if (matches(sites[j], to) == 1)
                (void)cp->patch(sites[j], to, from, sizeof(stock));
            clean &= matches(sites[j], from) == 1;
        }
        option->action_text = clean ? "Failed; rolled back" : "Cold boot required";
        return;
    }
    option->action_text = restore ? "Stock bytes verified" : "Patched bytes verified";
}

static int restore_action;
static PilotUiOption options[] = {
    {.label = "Apply HD oversample", .kind = PILOT_UI_OPT_ACTION,
     .action_text = "Apply", .on_change = change},
    {.label = "Restore HD readout", .kind = PILOT_UI_OPT_ACTION,
     .action_text = "Restore", .on_change = change, .user = &restore_action},
};

__attribute__((visibility("default")))
PilotStatus pilot_module_init(const PilotApi *api)
{
    if (!api || api->abi_version != PILOT_ABI_VERSION || api->struct_size < sizeof(*api))
        return PILOT_STATUS_INVALID_ARGUMENT;
    if (!(api->feature_flags & PILOT_FEATURE_CP_MEMORY) || !api->cp_mem ||
        api->cp_mem->struct_size < sizeof(*api->cp_mem) ||
        !api->cp_mem->read || !api->cp_mem->patch)
        return PILOT_STATUS_UNSUPPORTED;
    cp = api->cp_mem;
    return pilot_ui_register_options("hdos.so", options, sizeof(options) / sizeof(options[0]));
}
