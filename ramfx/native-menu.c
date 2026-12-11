/* FX30 6.01 QEMU: independent native RAMFX menu. */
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
#define ACTION_RID 0x02fffd02u
#define PREVIEW_GID 0x4b7u
#define LIST_SCREEN 0x276u
#define SCREEN_NONE 0x407u

typedef void *(*lookup_fn)(void *, const char *);
typedef void (*text_rid_fn)(void *, uint32_t);
typedef void (*text_cstr_fn)(void *, const char *);

static text_rid_fn original_rid;
static text_cstr_fn original_cstr;
#ifdef RAMFX_SUBMENU
#define FIRST_GID 0x1fcu
#define STATE_COUNT 0x4b8u
/* Two-level pseudo-nested design (ramfx/menu-next-plan.md), positional slots:
   exactly SLOT_COUNT rows are enumerated at all times; every level transition
   rewrites the per-slot contents and the descriptor count.  Because slots sit
   at stock positions 0..SLOT_COUNT-1, the stock-rid cursor-resolution thread
   (which bypasses the paint substitution via a thread-local) always resolves
   text positionally -- the label it finds is whatever the slot currently means,
   which is correct by construction regardless of the logical row. */
enum { LV_CAT, LV_RAW, LV_BURST, LV_LOOKS };
enum { ACT_OPEN, ACT_RAW, ACT_BURST, ACT_LOOK, ACT_BACK, ACT_CLOSE };
enum { AV_ALWAYS, AV_RAW, AV_BURST };
#define SLOT_COUNT 6
#define LEVEL_COUNT 4
static const struct rowdef {
    const char *label;
    uint8_t action, value, avail;
} level_rows[LEVEL_COUNT][SLOT_COUNT] = {
    [LV_CAT] = {
        {"RAW Settings",   ACT_OPEN,  LV_RAW,   AV_ALWAYS},
        {"Burst Settings", ACT_OPEN,  LV_BURST, AV_ALWAYS},
        {"Creative Looks", ACT_OPEN,  LV_LOOKS, AV_ALWAYS},
        {"Back",           ACT_CLOSE, 0,        AV_ALWAYS},
    },
    [LV_RAW] = {
        {"RAW: Lossless",     ACT_RAW, 1, AV_RAW},
        {"RAW: Compressed",   ACT_RAW, 5, AV_RAW},
        {"RAW: Uncompressed", ACT_RAW, 0, AV_RAW},
        {"Back",              ACT_BACK, 0, AV_ALWAYS},
    },
    [LV_BURST] = {
        {"Burst: Hi+",    ACT_BURST, 0, AV_BURST},
        {"Burst: Hi",     ACT_BURST, 1, AV_BURST},
        {"Burst: Mid",    ACT_BURST, 2, AV_BURST},
        {"Burst: Lo",     ACT_BURST, 3, AV_BURST},
        {"Drive: Single", ACT_BURST, 4, AV_BURST},
        {"Back",          ACT_BACK,  0, AV_ALWAYS},
    },
    [LV_LOOKS] = {
        {"Looks: Stock",    ACT_LOOK, 0, AV_ALWAYS},
        {"Looks: FL2-FL3",  ACT_LOOK, 1, AV_ALWAYS},
        {"Looks: Fujifilm", ACT_LOOK, 2, AV_ALWAYS},
        {"Looks: Leica",    ACT_LOOK, 3, AV_ALWAYS},
        {"Back",            ACT_BACK, 0, AV_ALWAYS},
    },
};
static const uint8_t level_count[LEVEL_COUNT] = {4, 4, 6, 5};
/* Stock inline-table rid order at 0x43a8180, used for preimage verification and
   for the positional cursor-resolution mapping in set_text. */
static const uint32_t stock_rids[9] = {
    0x021c62b0, 0x021c6d68, 0x021c647e, 0x021c641b, 0x021c63bb,
    0x021c6522, 0x021c6432, 0x021c6ba1, 0x021c7ae8,
};
_Static_assert(FIRST_GID + SLOT_COUNT <= STATE_COUNT && PREVIEW_GID < STATE_COUNT,
               "RAMFX IDs must fit the stock state table");
static _Alignas(8) unsigned char descriptor[0x50 + SLOT_COUNT * 0x10];
typedef void *(*ctrl_fn)(void *, void *, void *, void *, uint32_t);
typedef void *(*view_fn)(void *, void *, void *, uint32_t, uint32_t);
typedef uint32_t (*event_fn)(void *, void *);
typedef void (*leave_fn)(void *, void *);
typedef uint32_t *(*id_fn)(void);
typedef uint32_t (*get_fn)(void);
typedef void (*set_fn)(uint32_t);
typedef void (*close_fn)(void *, void *);
typedef void (*refresh_fn)(void *, uint32_t);
typedef const void *(*setting_fn)(void *, uint32_t);
static ctrl_fn original_ctrl;
static view_fn original_view;
static event_fn original_confirm, original_shortcut, original_shortcut2, original_event;
static leave_fn original_leave;
static refresh_fn original_refresh;
static setting_fn original_setting;
static void *list_owner;
static void *view_owner;
static uintptr_t app_base;
static _Alignas(8) unsigned char action_rows[SLOT_COUNT][0xa0];
static _Alignas(8) unsigned char paint_rows[SLOT_COUNT][0xa0];
static uintptr_t list_vtable[0xb8 / sizeof(uintptr_t)];
static uintptr_t view_vtable[9];
static uintptr_t settings_vtable[0x930 / sizeof(uintptr_t)];
static _Alignas(8) unsigned char pages[0x407 * 0x58];
static char action_text[SLOT_COUNT][32];
static _Thread_local int rendering_actions;
static int cur_level;
static int cur_pack;
static uint32_t last_refresh_flags;
static int have_refresh_flags;

/* CP engine hook: a future module may export a strong definition; the weak
   stub keeps the menu functional (state-only) until the CP chain lands. */
__attribute__((weak, visibility("default"))) int ramfx_apply_look_pack(int pack)
{
    fprintf(stderr, "FX30_RAMFX_LOOK pack=%d engine=stub\n", pack);
    return 0;
}

static int our_group(void)
{
    return *((id_fn)(app_base + 0x29338e8))() == PREVIEW_GID;
}

static void select_row(uint32_t slot)
{
    *((id_fn)(app_base + 0x2933938))() = FIRST_GID + slot;
    *((id_fn)(app_base + 0x2933988))() = FIRST_GID + slot;
}

static int still_mode(void)
{
    return *((id_fn)(app_base + 0x293c9e4))() == 0;
}

static uint32_t raw_available(void)
{
    return still_mode() && ((get_fn)(app_base + 0x1de42d0))();
}

static uint32_t burst_available(void)
{
    return still_mode() && ((get_fn)(app_base + 0x1e231fc))() <= 1 &&
           ((get_fn)(app_base + 0x1e25684))() <= 3;
}

static uint32_t always_available(void)
{
    return 1;
}

/* Per-slot level-aware visibility predicates: a row is visible exactly when its
   slot is populated in the current level.  Six distinct trampolines because the
   stock predicate ABI carries no row context. */
static uint32_t slot_visible_0(void) { return 0 < level_count[cur_level]; }
static uint32_t slot_visible_1(void) { return 1 < level_count[cur_level]; }
static uint32_t slot_visible_2(void) { return 2 < level_count[cur_level]; }
static uint32_t slot_visible_3(void) { return 3 < level_count[cur_level]; }
static uint32_t slot_visible_4(void) { return 4 < level_count[cur_level]; }
static uint32_t slot_visible_5(void) { return 5 < level_count[cur_level]; }
static const uintptr_t slot_visibility[SLOT_COUNT] = {
    (uintptr_t)slot_visible_0, (uintptr_t)slot_visible_1, (uintptr_t)slot_visible_2,
    (uintptr_t)slot_visible_3, (uintptr_t)slot_visible_4, (uintptr_t)slot_visible_5,
};

static uintptr_t availability(uint8_t which)
{
    return which == AV_RAW ? (uintptr_t)raw_available :
           which == AV_BURST ? (uintptr_t)burst_available : (uintptr_t)always_available;
}

/* Refresh the per-level variable parts of one slot: the availability predicate
   in the paint copy and the label snapshot.  Everything else in row memory is
   positional-invariant and initialized once at install time. */
static void write_slot(uint32_t slot)
{
    const struct rowdef *r = &level_rows[cur_level][slot];
    uintptr_t avail = availability(r->avail);
    memcpy(paint_rows[slot] + 0x50, &avail, sizeof(avail));
}

static const void *presentation_setting(void *model, uint32_t gid)
{
    uint32_t row = gid - FIRST_GID;
    if (rendering_actions && row < SLOT_COUNT && our_group())
        return paint_rows[row];
    return original_setting(model, gid);
}

static void refresh_list(void *view, uint32_t flags)
{
    int previous = rendering_actions;
    last_refresh_flags = flags;
    have_refresh_flags = 1;
    rendering_actions = our_group();
    original_refresh(view, flags);
    rendering_actions = previous;
}

static void force_repaint(void)
{
    if (!view_owner || !original_refresh)
        return;
    fprintf(stderr, "FX30_RAMFX_LIST REFRESH flags=%#x\n",
            have_refresh_flags ? last_refresh_flags : 0);
    original_refresh(view_owner, have_refresh_flags ? last_refresh_flags : 0);
}

static void snapshot_labels(void)
{
    uint32_t raw = ((get_fn)(app_base + 0x1e312a0))();
    uint32_t drive = ((get_fn)(app_base + 0x1e231fc))();
    uint32_t speed = ((get_fn)(app_base + 0x1e25684))();
    int still = still_mode();
    int main_raw = raw_available();
    for (uint32_t i = 0; i < SLOT_COUNT; ++i) {
        if (i >= level_count[cur_level]) {
            action_text[i][0] = 0;
            continue;
        }
        const struct rowdef *r = &level_rows[cur_level][i];
        int active = 0;
        if (r->action == ACT_RAW)
            active = main_raw && raw == r->value;
        else if (r->action == ACT_BURST)
            active = still && (r->value == 4 ? drive == 0 :
                               drive == 1 && speed == r->value);
        else if (r->action == ACT_LOOK)
            active = cur_pack == (int)r->value;
        snprintf(action_text[i], sizeof(action_text[i]), "%s%s",
                 r->label, active ? " *" : "");
    }
}

static void enter_level(int level, const char *why)
{
    cur_level = level;
    for (uint32_t i = 0; i < SLOT_COUNT; ++i)
        if (i < level_count[level])
            write_slot(i);
    snapshot_labels();
    select_row(0);
    fprintf(stderr, "FX30_RAMFX_LIST LEVEL=%d why=%s count=%u\n",
            level, why, level_count[level]);
    force_repaint();
}

static void list_leave(void *ctrl, void *event)
{
    original_leave(ctrl, event);
    if (ctrl == list_owner) {
        list_owner = NULL;
        view_owner = NULL;
        fprintf(stderr, "FX30_RAMFX_LIST RETURN phase=leave\n");
    }
}

static void *list_ctrl(void *buf, void *a, void *b, void *c, uint32_t flags)
{
    int ours = our_group();
    if (ours) {
        cur_level = LV_CAT;
        for (uint32_t i = 0; i < SLOT_COUNT; ++i)
            if (i < level_count[LV_CAT])
                write_slot(i);
        snapshot_labels();
        select_row(0);
        fprintf(stderr, "FX30_RAMFX_LIST ENTER group=%#x row=%#x screen=%#x\n",
                PREVIEW_GID, FIRST_GID, LIST_SCREEN);
    }
    void *result = original_ctrl(buf, a, b, c, flags);
    if (ours && result) {
        if (*(uintptr_t *)result == app_base + 0x45cd678) {
            list_owner = result;
            *(uintptr_t **)result = list_vtable + 2;
        } else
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
    snapshot_labels();
    int previous = rendering_actions;
    rendering_actions = 1;
    void *result = original_view(buf, a, b, pool, screen);
    rendering_actions = previous;
    if (result && *(uintptr_t *)result == app_base + 0x440c928) {
        *(uintptr_t **)result = view_vtable + 2;
        view_owner = result;
    }
    fprintf(stderr, "FX30_RAMFX_LIST VIEW_%s\n", result ? "READY" : "NULL");
    return result;
}

static void close_list(void *ctrl)
{
    unsigned char *object = ctrl;
    void *manager = *(void **)(object + 0x10f50);
    if (!manager)
        return;
    /* Same manager/handle ABI as the stock close path at 0x25d5c18. */
    close_fn *vtable = *(close_fn **)manager;
    if (vtable && vtable[4]) {
        fprintf(stderr, "FX30_RAMFX_LIST RETURN phase=request\n");
        vtable[4](manager, object + 0x10f48);
    }
}

static int set_raw(uint32_t value)
{
    if ((value != 0 && value != 1 && value != 5) || !raw_available()) {
        fprintf(stderr, "FX30_RAMFX_SET rejected=raw-slot-or-value\n");
        return 0;
    }
    get_fn get = (get_fn)(app_base + 0x1e312a0);
    set_fn set = (set_fn)(app_base + 0x1e48e90);
    uint32_t before = get();
    if (before != value)
        set(value);
    uint32_t after = get();
    fprintf(stderr, "FX30_RAMFX_SET RAW before=%u requested=%u after=%u\n",
            before, value, after);
    return after == value;
}

static int set_burst(uint32_t value)
{
    if (value > 4)
        return 0;
    get_fn get_drive = (get_fn)(app_base + 0x1e231fc);
    get_fn get_speed = (get_fn)(app_base + 0x1e25684);
    set_fn set_drive = (set_fn)(app_base + 0x1e36a9c);
    set_fn set_speed = (set_fn)(app_base + 0x1e36b28);
    uint32_t old_drive = get_drive(), old_speed = get_speed();
    if (old_drive > 1 || old_speed > 3) {
        fprintf(stderr, "FX30_RAMFX_SET rejected=unsupported-drive-state drive=%u speed=%u\n",
                old_drive, old_speed);
        return 0;
    }
    uint32_t drive = value != 4;
    if (old_drive != drive)
        set_drive(drive);
    if (drive && get_drive() == drive && get_speed() != value)
        set_speed(value);
    uint32_t after_drive = get_drive(), after_speed = get_speed();
    fprintf(stderr, "FX30_RAMFX_SET BURST before=%u/%u requested=%u/%u after=%u/%u\n",
            old_drive, old_speed, drive, value, after_drive, after_speed);
    if (after_drive == drive && (!drive || after_speed == value))
        return 1;
    if (drive && after_speed != old_speed)
        set_speed(old_speed);
    if (after_drive != old_drive)
        set_drive(old_drive);
    fprintf(stderr, "FX30_RAMFX_SET BURST rollback=%u/%u\n", get_drive(), get_speed());
    return 0;
}

static uint32_t confirm(void *ctrl, void *event)
{
    if (ctrl != list_owner || !our_group())
        return original_confirm(ctrl, event);
    uint32_t slot = *((id_fn)(app_base + 0x2933988))() - FIRST_GID;
    if (slot >= level_count[cur_level]) {
        fprintf(stderr, "FX30_RAMFX_LIST CONFIRM ignored=stale-slot slot=%u level=%d\n",
                slot, cur_level);
        return 1;
    }
    const struct rowdef *r = &level_rows[cur_level][slot];
    fprintf(stderr, "FX30_RAMFX_LIST CONFIRM slot=%u level=%d action=%u value=%u\n",
            slot, cur_level, r->action, r->value);
    switch (r->action) {
    case ACT_OPEN:
        enter_level(r->value, "open");
        return 1;
    case ACT_BACK:
        enter_level(LV_CAT, "back-row");
        return 1;
    case ACT_CLOSE:
        close_list(ctrl);
        return 1;
    case ACT_LOOK:
        cur_pack = r->value;
        ramfx_apply_look_pack(r->value);
        close_list(ctrl);
        return 1;
    case ACT_RAW:
        if (!still_mode()) {
            fprintf(stderr, "FX30_RAMFX_SET rejected=not-still\n");
            return 1;
        }
        if (set_raw(r->value))
            close_list(ctrl);
        return 1;
    case ACT_BURST:
        if (!still_mode()) {
            fprintf(stderr, "FX30_RAMFX_SET rejected=not-still\n");
            return 1;
        }
        if (set_burst(r->value))
            close_list(ctrl);
        return 1;
    }
    return 1;
}

static uint32_t shortcut(void *ctrl, void *event)
{
    if (ctrl != list_owner || !our_group())
        return original_shortcut(ctrl, event);
    if (cur_level != LV_CAT)
        enter_level(LV_CAT, "shortcut");
    else
        close_list(ctrl);
    return 1;
}

static uint32_t shortcut2(void *ctrl, void *event)
{
    if (ctrl != list_owner || !our_group())
        return original_shortcut2(ctrl, event);
    if (cur_level != LV_CAT)
        enter_level(LV_CAT, "shortcut2");
    else
        close_list(ctrl);
    return 1;
}

static uint32_t event_diag(void *ctrl, void *event)
{
    if (ctrl == list_owner)
        fprintf(stderr, "FX30_RAMFX_LIST EVENT type=%#x\n",
                event ? *(const uint32_t *)event : 0);
    return original_event(ctrl, event);
}
#else
static _Alignas(8) unsigned char descriptor[0x60];
#endif
static int attempted;

static void set_text(void *sprite, uint32_t rid)
{
#ifdef RAMFX_SUBMENU
    /* Positional text resolution: our own rids map 1:1 to slots, and the stock
       rids the cursor-resolution thread produces (through the unsubscripted
       stock table, because the paint substitution is thread-local) map back to
       the same slots.  Either way the slot's current label is correct. */
    if (our_group()) {
        for (uint32_t i = 0; i < SLOT_COUNT; ++i)
            if (rid == ACTION_RID + i) {
                original_cstr(sprite, action_text[i][0] ? action_text[i] : "");
                return;
            }
        for (uint32_t i = 0; i < SLOT_COUNT; ++i)
            if (rid == stock_rids[i]) {
                original_cstr(sprite, action_text[i][0] ? action_text[i] : "");
                return;
            }
    }
    switch (rid) {
    case 0x0204e07cu:
    case 0x0204e6d8u:
    case 0x021c7c6cu:
    case 0x021c7c6du:
    case 0x0204e62bu: case 0x021c64f0u:
    case 0x0204e100u: case 0x021c61dcu:
    case 0x0204e39au: case 0x021c6710u:
    case 0x021c79adu: case 0x021c7876u:
    case 0x021c7788u: case 0x021c6b11u:
    case 0x0204e91cu: case 0x021c7923u:
    case 0x0204e919u: case 0x021c6679u:
    case 0x021c6692u: case 0x021c6f88u:
    case 0x021c646cu: case 0x021c6d1fu:
    case 0x021c7b16u: case 0x021c6ec7u:
    case 0x021c7801u: case 0x021c6e03u:
    case 0x021c6291u: case 0x021c675cu:
        if (our_group())
            rid = EMPTY_RID;
        break;
    }
#endif
    if (rid == LABEL_RID || rid == EMPTY_RID)
        original_cstr(sprite, rid == LABEL_RID ? "RAMFX" : "");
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
    uintptr_t *confirm_got = (void *)(base + 0x4789590);
    uintptr_t *shortcut_got = (void *)(base + 0x478f638);
    uintptr_t *shortcut2_got = (void *)(base + 0x4717d80);
    uintptr_t *setting_got = (void *)(base + 0x470cc70);
    const uintptr_t *vtable = (void *)(base + 0x45cd668);
    const uintptr_t *stock_view_vtable = (void *)(base + 0x440c918);
    const uintptr_t *stock_settings_vtable = (void *)(base + 0x431a878);
    const unsigned char *stock_setting = (void *)(base + 0x43a5f40);
    if (*pages_got != base + 0x3d37850 ||
        *(const uintptr_t *)(*pages_got + LIST_SCREEN * 0x58) != base + 0x20a1f78 ||
        *(const uintptr_t *)(*pages_got + LIST_SCREEN * 0x58 + 8) != base + 0x2005e50 ||
        *confirm_got != base + 0x247892c || *shortcut_got != base + 0x2479028 ||
        *shortcut2_got != base + 0x2478ba0 ||
        *(const uintptr_t *)(base + 0x4701fb0) != (uintptr_t)vtable ||
        *(const uintptr_t *)(base + 0x476f090) != (uintptr_t)stock_view_vtable ||
        *(const uintptr_t *)(base + 0x4728e38) != base + 0x44c58f0 ||
        *setting_got != (uintptr_t)stock_settings_vtable ||
        stock_view_vtable[4] != base + 0x20a2094 ||
        stock_settings_vtable[4] != base + 0x1dbcee0 ||
        vtable[4] != base + 0x2478484 || vtable[5] != base + 0x2477bf8)
        return "list_preimage";
    if (*(const uintptr_t *)(base + 0x471bae8) != base + 0x78a7ee0 ||
        *(const uintptr_t *)(base + 0x4783120) != base + 0x480fe10 ||
        *(const uintptr_t *)(base + 0x480fe10 + FIRST_GID * 8) != (uintptr_t)stock_setting ||
        *(const uintptr_t *)(base + 0x48123d0 + FIRST_GID * 8) ||
        *(const uintptr_t *)(base + 0x43a8180 + 0x58) != (uintptr_t)stock_setting ||
        *(const uint32_t *)(base + 0x43a8180 + 0x50) != FIRST_GID ||
        *(const uint32_t *)stock_setting != stock_rids[0] ||
        *(const uintptr_t *)(stock_setting + 0x38) != base + 0x43bc158 ||
        *(const uint32_t *)(base + 0x43bc15c) != 0x0204e07c ||
        *(const uint32_t *)(base + 0x43bc164) != 0x021c7c6c ||
        *(const uint32_t *)(base + 0x43bc1f4) != 0x0204e6d8 ||
        *(const uint32_t *)(base + 0x43bc1fc) != 0x021c7c6d ||
        *(const uint32_t *)(stock_setting + 0x9c) != 0x4ba)
        return "status_preimage";
    for (size_t i = 0; i < 9; ++i) {
        const uintptr_t *entry = (const void *)(base + 0x43a8180 + 0x50 + i * 0x10);
        uintptr_t setting = *(const uintptr_t *)(base + 0x480fe10 + (FIRST_GID + i) * 8);
        if (entry[0] != FIRST_GID + i || !setting || entry[1] != setting ||
            *(const uint32_t *)setting != stock_rids[i])
            return "action_preimage";
    }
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
        (uintptr_t)shortcut2_got & ~(uintptr_t)(page_size - 1),
        (uintptr_t)setting_got & ~(uintptr_t)(page_size - 1),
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
    const uint32_t screen = LIST_SCREEN;
#else
    const uint32_t screen = none, count = 0;
#endif
    const uintptr_t null_ptr = 0;
    memcpy(descriptor, &label, sizeof(label));
    memcpy(descriptor + 4, &empty, sizeof(empty));
    memcpy(descriptor + 0xc, &screen, sizeof(screen));
    memcpy(descriptor + 0x30, &null_ptr, sizeof(null_ptr));
    memset(descriptor + 0x39, 1, 9);
#ifndef RAMFX_SUBMENU
    memcpy(descriptor + 0x44, &count, sizeof(count));
#endif

#ifdef RAMFX_SUBMENU
    for (uint32_t i = 0; i < SLOT_COUNT; ++i) {
        unsigned char *action_row = action_rows[i];
        uint32_t rid = ACTION_RID + i, id = FIRST_GID + i;
        const uint32_t wildcard = 0x4ba;
        uintptr_t setting = (uintptr_t)action_row, visible = slot_visibility[i];
        /* Match the stock action-only descriptor shape, not the Wi-Fi option shape. */
        memcpy(action_row, (const void *)(base + 0x43f8590), 0x38);
        memcpy(action_row, &rid, sizeof(rid));
        memcpy(action_row + 0xc, &empty, sizeof(empty));
        memcpy(action_row + 0x14, &wildcard, sizeof(wildcard));
        memcpy(action_row + 0x20, &none, sizeof(none));
        memset(action_row + 0x2b, 1, 9);
        memcpy(action_row + 0x50, &visible, sizeof(visible));
        /* The inline descriptor enumerates the row; the paint lookup supplies availability. */
        memcpy(action_row + 0x9c, stock_setting + 0x9c, sizeof(uint32_t));
        memcpy(descriptor + 0x50 + i * 0x10, &id, sizeof(id));
        memcpy(descriptor + 0x58 + i * 0x10, &setting, sizeof(setting));
        memcpy(paint_rows[i], action_row, sizeof(action_rows[i]));
    }
    cur_level = LV_CAT;
    for (uint32_t i = 0; i < SLOT_COUNT; ++i)
        if (i < level_count[LV_CAT])
            write_slot(i);
    { uint32_t n = SLOT_COUNT; memcpy(descriptor + 0x44, &n, sizeof(n)); }

    memcpy(pages, (const void *)*pages_got, sizeof(pages));
    original_ctrl = (ctrl_fn)(base + 0x2005e50);
    original_view = (view_fn)(base + 0x20a1f78);
    original_confirm = (event_fn)*confirm_got;
    original_shortcut = (event_fn)*shortcut_got;
    original_shortcut2 = (event_fn)*shortcut2_got;
    original_refresh = (refresh_fn)stock_view_vtable[4];
    original_setting = (setting_fn)stock_settings_vtable[4];
    original_leave = (leave_fn)vtable[5];
    original_event = (event_fn)vtable[4];
    memcpy(list_vtable, vtable, sizeof(list_vtable));
    list_vtable[5] = (uintptr_t)list_leave;
    list_vtable[4] = (uintptr_t)event_diag;
    memcpy(view_vtable, stock_view_vtable, sizeof(view_vtable));
    view_vtable[4] = (uintptr_t)refresh_list;
    memcpy(settings_vtable, stock_settings_vtable, sizeof(settings_vtable));
    settings_vtable[4] = (uintptr_t)presentation_setting;
    app_base = base;
    const uintptr_t ctrl_hook = (uintptr_t)list_ctrl, view_hook = (uintptr_t)list_view;
    memcpy(pages + LIST_SCREEN * 0x58, &view_hook, sizeof(view_hook));
    memcpy(pages + LIST_SCREEN * 0x58 + 8, &ctrl_hook, sizeof(ctrl_hook));
    *confirm_got = (uintptr_t)confirm;
    *shortcut_got = (uintptr_t)shortcut;
    *shortcut2_got = (uintptr_t)shortcut2;
    *setting_got = (uintptr_t)(settings_vtable);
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
                "actions"
#else
                "disabled"
#endif
        );
    }
    return result;
}
