/* FX30 6.01 QEMU: independent, read-only native RAMFX menu. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <link.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define LABEL_RID 0x02fffd00u
#define EMPTY_RID 0x02fffd01u
#define STATUS_RID 0x02fffd02u
#define PREVIEW_GID 0x4b7u
#define LIST_SCREEN 0x277u
#define SCREEN_NONE 0x407u

typedef void *(*lookup_fn)(void *, const char *);
typedef void (*text_rid_fn)(void *, uint32_t);
typedef void (*text_cstr_fn)(void *, const char *);

static text_rid_fn original_rid;
static text_cstr_fn original_cstr;
static _Alignas(8) unsigned char descriptor[0x60];
#ifdef RAMFX_SUBMENU
/* Stock 0x277 already uses 0x1fc. Borrow its cursor token, not its action. */
#define STATUS_GID 0x1fcu
#define STATE_COUNT 0x4b8u
#define STOCK_STATUS_LABEL_RID 0x021c62b0u
_Static_assert(STATUS_GID < STATE_COUNT && PREVIEW_GID < STATE_COUNT,
               "RAMFX IDs must fit the stock state table");
typedef void *(*ctrl_fn)(void *, void *, void *, void *, uint32_t);
typedef void *(*view_fn)(void *, void *, void *, uint32_t, uint32_t);
typedef uint32_t (*event_fn)(void *, void *);
typedef void (*leave_fn)(void *, void *);
typedef uint32_t *(*id_fn)(void);
static ctrl_fn original_ctrl;
static view_fn original_view;
static event_fn original_confirm, original_shortcut, original_back, original_back2, original_event;
static leave_fn original_leave;
static void *list_owner;
static uintptr_t app_base;
static _Alignas(8) unsigned char status_row[0xa0];
static uintptr_t list_vtable[0xb8 / sizeof(uintptr_t)];
static _Alignas(8) unsigned char pages[0x407 * 0x58];
static _Alignas(8) unsigned char list_layout[20 * 0x58];
static size_t guest_page_size;

static int our_group(void)
{
    return *((id_fn)(app_base + 0x29338e8))() == PREVIEW_GID;
}

static void select_status(void)
{
    *((id_fn)(app_base + 0x2933938))() = STATUS_GID;
    *((id_fn)(app_base + 0x2933988))() = STATUS_GID;
}

static void list_leave(void *ctrl, void *event)
{
    original_leave(ctrl, event);
    if (ctrl == list_owner) {
        list_owner = NULL;
        fprintf(stderr, "FX30_RAMFX_LIST RETURN phase=leave\n");
    }
}

static void *list_ctrl(void *buf, void *a, void *b, void *c, uint32_t flags)
{
    int ours = our_group();
    if (ours) {
        select_status();
        fprintf(stderr, "FX30_RAMFX_LIST ENTER group=%#x row=%#x screen=%#x\n",
                PREVIEW_GID, STATUS_GID, LIST_SCREEN);
    }
    void *result = original_ctrl(buf, a, b, c, flags);
    if (ours && result) {
        list_owner = result;
        if (*(uintptr_t *)result == app_base + 0x4646cc8)
            *(uintptr_t **)result = list_vtable + 2;
        else
            fprintf(stderr, "FX30_RAMFX_LIST warning=unexpected_vtable\n");
    }
    if (ours)
        fprintf(stderr, "FX30_RAMFX_LIST CTRL_%s\n", result ? "READY" : "NULL");
    return result;
}

static void *list_view(void *buf, void *a, void *b, uint32_t pool, uint32_t screen)
{
    if (!our_group())
        return original_view(buf, a, b, pool, screen);
    select_status();
    uintptr_t *layout_got = (void *)(app_base + 0x4714e28);
    const uintptr_t stock_layout = app_base + 0x44d14a0;
    void *page = (void *)((uintptr_t)layout_got & ~(uintptr_t)(guest_page_size - 1));
    int scoped_layout = *layout_got == stock_layout &&
        mprotect(page, guest_page_size, PROT_READ | PROT_WRITE) == 0;
    if (scoped_layout)
        *layout_got = (uintptr_t)list_layout;
    else
        fprintf(stderr, "FX30_RAMFX_LIST warning=layout_not_applied\n");
    void *result = original_view(buf, a, b, pool, screen);
    if (scoped_layout) {
        *layout_got = stock_layout;
        if (mprotect(page, guest_page_size, PROT_READ) != 0)
            fprintf(stderr, "FX30_RAMFX_LIST warning=layout_protection_restore_failed\n");
    }
    fprintf(stderr, "FX30_RAMFX_LIST VIEW_%s\n", result ? "READY" : "NULL");
    return result;
}

static uint32_t confirm(void *ctrl, void *event)
{
    if (our_group()) {
        fprintf(stderr, "FX30_RAMFX_LIST CONFIRM consumed=1 ev=%#x\n",
                event ? *(const uint32_t *)event : 0);
        return 1;
    }
    return original_confirm(ctrl, event);
}

static uint32_t shortcut(void *ctrl, void *event)
{
    /* BTN_RIGHT (not a shortcut): opens 0x2e0 regardless of the row screen ID. */
    if (our_group()) {
        fprintf(stderr, "FX30_RAMFX_LIST RIGHT consumed=1 ev=%#x\n",
                event ? *(const uint32_t *)event : 0);
        return 1;
    }
    return original_shortcut(ctrl, event);
}

/* Diagnostic passthroughs: never consume, only record what each key delivers. */
static uint32_t back_diag(void *ctrl, void *event)
{
    uint32_t ev = event ? *(const uint32_t *)event : 0;
    if (our_group())
        fprintf(stderr, "FX30_RAMFX_LIST BACK ev=%#x\n", ev);
    uint32_t result = original_back(ctrl, event);
    if (our_group())
        fprintf(stderr, "FX30_RAMFX_LIST BACK ret=%#x\n", result);
    return result;
}

static uint32_t back2_diag(void *ctrl, void *event)
{
    uint32_t ev = event ? *(const uint32_t *)event : 0;
    if (our_group())
        fprintf(stderr, "FX30_RAMFX_LIST BACK2 ev=%#x\n", ev);
    uint32_t result = original_back2(ctrl, event);
    if (our_group())
        fprintf(stderr, "FX30_RAMFX_LIST BACK2 ret=%#x\n", result);
    return result;
}

static uint32_t event_diag(void *ctrl, void *event)
{
    if (ctrl == list_owner)
        fprintf(stderr, "FX30_RAMFX_LIST EVENT type=%#x\n",
                event ? *(const uint32_t *)event : 0);
    return original_event(ctrl, event);
}
#endif
static int attempted;

static void set_text(void *sprite, uint32_t rid)
{
#ifdef RAMFX_SUBMENU
    /* The list renderer resolves its cursor ID through the stock setting
       table, separately from the inline descriptor used to enumerate rows. */
    switch (rid) {
    case STOCK_STATUS_LABEL_RID:
        if (our_group())
            rid = STATUS_RID;
        break;
    case 0x0204e07cu:
    case 0x0204e6d8u:
    case 0x021c7c6cu:
    case 0x021c7c6du:
        if (our_group())
            rid = EMPTY_RID;
        break;
    }
#endif
    if (rid == LABEL_RID || rid == EMPTY_RID || rid == STATUS_RID)
        original_cstr(sprite, rid == LABEL_RID ? "RAMFX" : rid == STATUS_RID ? "Status - read only" : "");
    else
        original_rid(sprite, rid);
}

static const char *install(uintptr_t base, lookup_fn lookup, void *handle)
{
    static const uint32_t header[] = {0x2f, 0x020061c4, 12, 0};
    static const uintptr_t empty_row[3] = {0};
    static const uint32_t template_prefix[] = {0x021c6446, 0x021c7a02, 0xffffffff, 0x276};
    uint32_t *group = (void *)(base + 0x3d340d0);
    uintptr_t *row = (void *)(base + 0x3d34200);
    uintptr_t *slot = (void *)(base + 0x48123d0 + PREVIEW_GID * 8);
    uintptr_t *text = (void *)(base + 0x47d0d48);
    const unsigned char *stock = (void *)(base + 0x43a86b0);
#ifdef RAMFX_SUBMENU
    uintptr_t *pages_got = (void *)(base + 0x46fa2e8);
    uintptr_t *confirm_got = (void *)(base + 0x4799dc0);
    uintptr_t *shortcut_got = (void *)(base + 0x473e4a8);
    const uintptr_t *vtable = (void *)(base + 0x4646cb8);
    const unsigned char *stock_setting = (void *)(base + 0x43a5f40);
    if (*pages_got != base + 0x3d37850 ||
        *(const uintptr_t *)(*pages_got + LIST_SCREEN * 0x58) != base + 0x212f288 ||
        *(const uintptr_t *)(*pages_got + LIST_SCREEN * 0x58 + 8) != base + 0x20067e4 ||
        *confirm_got != base + 0x259b274 || *shortcut_got != base + 0x259b438 ||
        *(const uintptr_t *)(base + 0x477aaa0) != base + 0x259b328 ||
        *(const uintptr_t *)(base + 0x47c1f28) != base + 0x259b3b0 ||
        *(const uintptr_t *)(base + 0x4706f30) != (uintptr_t)vtable ||
        vtable[4] != base + 0x259b69c || vtable[5] != base + 0x259b05c)
        return "list_preimage";
    if (*(const uintptr_t *)(base + 0x471bae8) != base + 0x78a7ee0 ||
        *(const uintptr_t *)(base + 0x4783120) != base + 0x480fe10 ||
        *(const uintptr_t *)(base + 0x480fe10 + STATUS_GID * 8) != (uintptr_t)stock_setting ||
        *(const uintptr_t *)(base + 0x48123d0 + STATUS_GID * 8) ||
        *(const uintptr_t *)(base + 0x43a8180 + 0x58) != (uintptr_t)stock_setting ||
        *(const uint32_t *)(base + 0x43a8180 + 0x50) != STATUS_GID ||
        *(const uint32_t *)stock_setting != STOCK_STATUS_LABEL_RID ||
        *(const uintptr_t *)(stock_setting + 0x38) != base + 0x43bc158 ||
        *(const uint32_t *)(base + 0x43bc15c) != 0x0204e07c ||
        *(const uint32_t *)(base + 0x43bc164) != 0x021c7c6c ||
        *(const uint32_t *)(base + 0x43bc1f4) != 0x0204e6d8 ||
        *(const uint32_t *)(base + 0x43bc1fc) != 0x021c7c6d ||
        *(const uint32_t *)(stock_setting + 0x9c) != 0x4ba ||
        *(const uintptr_t *)(base + 0x4714e28) != base + 0x44d14a0)
        return "status_preimage";
#endif

    if (memcmp(group, header, sizeof(header)) || memcmp(row, empty_row, sizeof(empty_row)))
        return "row_preimage";
    if (*slot || *(const uintptr_t *)(base + 0x47543b0) != base + 0x48123d0)
        return "gid_preimage";
    if (memcmp(stock, template_prefix, sizeof(template_prefix)) ||
        *(const uintptr_t *)(base + 0x4759ad0) != base + 0x3d27e88)
        return "table_preimage";

    const char *rid_name = "_ZN2ux6gfxeng10TextSprite9setStringEj";
    const char *cstr_name = "_ZN2ux6gfxeng10TextSprite9setStringEPKc";
    original_rid = (text_rid_fn)lookup(handle, rid_name);
    original_cstr = (text_cstr_fn)lookup(handle, cstr_name);
    if (!original_rid)
        original_rid = (text_rid_fn)lookup(RTLD_DEFAULT, rid_name);
    if (!original_cstr)
        original_cstr = (text_cstr_fn)lookup(RTLD_DEFAULT, cstr_name);
    if (!original_rid || !original_cstr)
        return "text_symbol";
    if (*text != (uintptr_t)original_rid && *text != base + 0x1591ce0)
        return "text_preimage";

    long page_size = sysconf(_SC_PAGESIZE);
    if (page_size <= 0 || (page_size & (page_size - 1)) != 0)
        return "page_size";
    uintptr_t page = (uintptr_t)group & ~(uintptr_t)(page_size - 1);
    if ((uintptr_t)(row + 3) > page + (uintptr_t)page_size)
        return "row_range";
    if (mprotect((void *)page, (size_t)page_size, PROT_READ | PROT_WRITE) != 0)
        return "row_protection";
#ifdef RAMFX_SUBMENU
    const uintptr_t got_pages[] = {
        (uintptr_t)pages_got & ~(uintptr_t)(page_size - 1),
        (uintptr_t)confirm_got & ~(uintptr_t)(page_size - 1),
        (uintptr_t)shortcut_got & ~(uintptr_t)(page_size - 1),
        (base + 0x477aaa0) & ~(uintptr_t)(page_size - 1),
        (base + 0x47c1f28) & ~(uintptr_t)(page_size - 1),
    };
    for (size_t i = 0; i < 5; i++) {
        if (mprotect((void *)got_pages[i], page_size, PROT_READ | PROT_WRITE) != 0) {
            while (i)
                mprotect((void *)got_pages[--i], page_size, PROT_READ);
            mprotect((void *)page, page_size, PROT_READ);
            return "list_protection";
        }
    }
#endif

    memcpy(descriptor, stock, 0x50);
    const uint32_t label = LABEL_RID, empty = EMPTY_RID, none = SCREEN_NONE;
#ifdef RAMFX_SUBMENU
    const uint32_t screen = LIST_SCREEN, count = 1, status = STATUS_RID, id = STATUS_GID;
#else
    const uint32_t screen = none, count = 0;
#endif
    const uintptr_t null_ptr = 0;
    memcpy(descriptor, &label, sizeof(label));
    memcpy(descriptor + 4, &empty, sizeof(empty));
    memcpy(descriptor + 0xc, &screen, sizeof(screen));
    memcpy(descriptor + 0x30, &null_ptr, sizeof(null_ptr));
    memset(descriptor + 0x39, 1, 9);
    memcpy(descriptor + 0x44, &count, sizeof(count));

#ifdef RAMFX_SUBMENU
    /* Copy only presentation, not the stock option table, getter or setter. */
    memcpy(status_row, stock_setting, 0x38);
    memcpy(status_row, &status, sizeof(status));
    memcpy(status_row + 0xc, &empty, sizeof(empty));
    memcpy(status_row + 0x20, &none, sizeof(none));
    memset(status_row + 0x2b, 1, 9);
    const uintptr_t visible = base + 0x1e34708;
    memcpy(status_row + 0x50, &visible, sizeof(visible));
    /* 0x1dd2824 requires a matching context or the stock 0x4ba wildcard. */
    memcpy(status_row + 0x9c, stock_setting + 0x9c, sizeof(uint32_t));
    memcpy(descriptor + 0x50, &id, sizeof(id));
    const uintptr_t settings_ptr = (uintptr_t)status_row;
    memcpy(descriptor + 0x58, &settings_ptr, sizeof(settings_ptr));

    memcpy(pages, (const void *)*pages_got, sizeof(pages));
    memcpy(list_layout, (const void *)(base + 0x44d14a0), sizeof(list_layout));
    /* Remove the stock Wi-Fi help widgets without changing their types. */
    static const unsigned char auxiliary_widgets[] = {2, 3, 4, 5, 8, 13, 14, 16};
    for (size_t i = 0; i < sizeof(auxiliary_widgets); i++) {
        unsigned char *item = list_layout + auxiliary_widgets[i] * 0x58;
        memset(item + 0x20, 0, 0x10);
        memcpy(item + 0x34, &empty, sizeof(empty));
        memset(item + 0x38, 0, 4);
        memset(item + 0x40, 0, 4);
    }
    original_ctrl = (ctrl_fn)(base + 0x20067e4);
    original_view = (view_fn)(base + 0x212f288);
    original_confirm = (event_fn)*confirm_got;
    original_shortcut = (event_fn)*shortcut_got;
    uintptr_t *back_got = (void *)(base + 0x477aaa0), *back2_got = (void *)(base + 0x47c1f28);
    original_back = (event_fn)*back_got;
    original_back2 = (event_fn)*back2_got;
    original_leave = (leave_fn)vtable[5];
    original_event = (event_fn)vtable[4];
    memcpy(list_vtable, vtable, sizeof(list_vtable));
    list_vtable[5] = (uintptr_t)list_leave;
    list_vtable[4] = (uintptr_t)event_diag;
    app_base = base;
    guest_page_size = page_size;
    const uintptr_t ctrl_hook = (uintptr_t)list_ctrl, view_hook = (uintptr_t)list_view;
    memcpy(pages + LIST_SCREEN * 0x58, &view_hook, sizeof(view_hook));
    memcpy(pages + LIST_SCREEN * 0x58 + 8, &ctrl_hook, sizeof(ctrl_hook));
    *confirm_got = (uintptr_t)confirm;
    *shortcut_got = (uintptr_t)shortcut;
    *back_got = (uintptr_t)back_diag;
    *back2_got = (uintptr_t)back2_diag;
    *pages_got = (uintptr_t)pages;
    for (size_t i = 0; i < 5; i++)
        if (mprotect((void *)got_pages[i], page_size, PROT_READ) != 0)
            fprintf(stderr, "FX30_RAMFX_MENU warning=got_protection_restore_failed\n");
#endif
    /* Publish the count only after initializing every RAM descriptor. */
    *text = (uintptr_t)set_text;
    *slot = (uintptr_t)descriptor;
    row[0] = PREVIEW_GID;
    row[2] = (uintptr_t)descriptor;
    __atomic_store_n(&group[2], 13, __ATOMIC_RELEASE);
    if (mprotect((void *)page, (size_t)page_size, PROT_READ) != 0)
        fprintf(stderr, "FX30_RAMFX_MENU warning=relro_restore_failed\n");
    return NULL;
}

__attribute__((visibility("default"))) void *dlsym(void *handle, const char *name)
{
    /* Keep the existing QEMU loader/device adapter in the chain. */
    lookup_fn libc_lookup = (lookup_fn)dlvsym(RTLD_NEXT, "dlsym", "GLIBC_2.17");
    if (!libc_lookup)
        return NULL;
    lookup_fn next = (lookup_fn)libc_lookup(RTLD_NEXT, "dlsym");
    if (!next)
        next = libc_lookup;
    void *result = next(handle, name);
    if (!program_invocation_short_name || strcmp(program_invocation_short_name, "im.elf") ||
        strcmp(name, "Application_System_Init"))
        return result;

    void *native = libc_lookup(handle, name);
    Dl_info info;
    if (native && dladdr(native, &info) && info.dli_fbase &&
        (uintptr_t)native - (uintptr_t)info.dli_fbase == 0x16ef760 &&
        !__atomic_exchange_n(&attempted, 1, __ATOMIC_ACQ_REL)) {
        const char *why = install((uintptr_t)info.dli_fbase, libc_lookup, handle);
        fprintf(stderr, "FX30_RAMFX_MENU %s reason=%s gid=0x4b7 submenu=%s\n",
                why ? "REJECTED" : "PUBLISHED", why ? why : "none",
#ifdef RAMFX_SUBMENU
                "status"
#else
                "disabled"
#endif
        );
    }
    return result;
}
