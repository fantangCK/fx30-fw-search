/* FX30 6.01 Open Gate output-table probe. No patch or write path. */
#define _GNU_SOURCE
#include "pilot.h"
#include "pilot_ui.h"

#include <string.h>

#if defined(__aarch64__) && defined(__GLIBC__)
__asm__(".symver dlsym,dlsym@GLIBC_2.17");
#endif

PILOT_DECLARE_MODULE_MODEL();

static const PilotApi *g_api;

static void check_output(PilotUiOption *option, void *user)
{
    (void)user;
    static const unsigned char stock[] = {0x00, 0x0f, 0x70, 0x08};
    static const unsigned char og[] = {0x00, 0x0f, 0x00, 0x0a};
    static const unsigned char og57[] = {0x80, 0x16, 0x00, 0x0f};
    static const unsigned char previous[] = {0x00, 0x0f, 0x70, 0x08, 0x3e, 0x04, 0, 0};
    static const unsigned char buffer_id[] = {0xd9, 0x02, 0, 0};
    static const unsigned char buffer57[] = {0x3f, 0x04, 0, 0};
    unsigned char table[sizeof(previous) + sizeof(stock) + sizeof(buffer_id)];
    const char *state = "Output unreadable";
    if (g_api->cp_mem->read(0x155d43cu, table, sizeof(table)) == PILOT_STATUS_OK) {
        const unsigned char *word = table + sizeof(previous);
        const unsigned char *id = word + sizeof(stock);
        int is57 = memcmp(word, og57, sizeof(og57)) == 0;
        if (memcmp(table, previous, sizeof(previous)) != 0)
            state = "Output layout mismatch";
        else if (is57 || memcmp(id, buffer57, sizeof(buffer57)) == 0)
            state = is57 && memcmp(id, buffer57, sizeof(buffer57)) == 0
                ? "Output 5760x3840" : "Output mixed 5.7K";
        else if (memcmp(id, buffer_id, sizeof(buffer_id)) != 0)
            state = "Output layout mismatch";
        else if (memcmp(word, stock, sizeof(stock)) == 0)
            state = "Output 3840x2160";
        else if (memcmp(word, og, sizeof(og)) == 0)
            state = "Output 3840x2560";
        else
            state = "Output unknown";
    }
    option->action_text = state;
    if (g_api->mlog && g_api->mlog->print)
        (void)g_api->mlog->print(g_api->mlog, state);
}

static PilotUiOption output_option = {
    .label = "Check OG output table",
    .kind = PILOT_UI_OPT_ACTION,
    .action_text = "Read",
    .on_change = check_output,
};

__attribute__((visibility("default")))
PilotStatus pilot_module_init(const PilotApi *api)
{
    if (!api || api->abi_version < PILOT_ABI_VERSION ||
        api->struct_size < sizeof(*api))
        return PILOT_STATUS_INVALID_ARGUMENT;
    if (!(api->feature_flags & PILOT_FEATURE_CP_MEMORY) || !api->cp_mem ||
        api->cp_mem->struct_size < sizeof(*api->cp_mem) || !api->cp_mem->read)
        return PILOT_STATUS_UNSUPPORTED;

    g_api = api;
    return pilot_ui_register_options("og.so", &output_option, 1);
}
