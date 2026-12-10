/* Host-only mock of the compare-and-write APIs. Never load on camera. */
#define FX30_TEST 1
#include "wildcard-fx30.c"
#include <assert.h>

static uint8_t gates[ARRAY_SIZE(raw_sites)];
static unsigned writes, fail_at;
static int no_rollback;

static size_t site(uintptr_t addr)
{
    for (size_t i = 0; i < ARRAY_SIZE(raw_sites); ++i)
        if (addr == appfw + raw_sites[i])
            return i;
    assert(0);
    return 0;
}

static int ap_read(uintptr_t addr, void *out, size_t len)
{
    assert(len == 1);
    *(uint8_t *)out = gates[site(addr)];
    return RAM_OK;
}

static int ap_patch(uintptr_t addr, const void *before, const void *after, size_t len)
{
    assert(len == 1);
    uint8_t *p = &gates[site(addr)];
    if (*p != *(const uint8_t *)before)
        return RAM_CONFLICT;
    if (no_rollback && *(const uint8_t *)after == 0)
        return RAM_IO;
    *p = *(const uint8_t *)after;
    return ++writes == fail_at ? RAM_IO : RAM_OK;
}

#ifdef FX30_LOOK_PROFILE
static int16_t slot[MATRIX_COUNT * MATRIX_COEFFS];
static int partial;
static int registry_ok = 1;
static unsigned cp_writes;

static int cp_read(uint64_t addr, void *out, size_t len)
{
    if (addr == LMAT_REGISTRY_VA) {
        const uint32_t registry[] = {registry_ok ? LMAT_ID : 0, LMAT_DATA_VA, LMAT_DATA_SIZE};
        assert(len == sizeof(registry));
        memcpy(out, registry, len);
    } else {
        assert(addr == LOOK_SLOT_VA && len == sizeof(slot));
        memcpy(out, slot, len);
    }
    return RAM_OK;
}

static int cp_patch(uint64_t addr, const void *before, const void *after, size_t len)
{
    assert(addr == LOOK_SLOT_VA && len == sizeof(slot));
    if (memcmp(slot, before, len) != 0)
        return RAM_CONFLICT;
    ++cp_writes;
    if (partial) {
        partial = 0;
        memcpy(slot, after, 9);
        return RAM_IO;
    }
    memcpy(slot, after, len);
    return RAM_OK;
}

static void test_looks(void)
{
    static const ColorAccess api = {.read = cp_read, .patch = cp_patch};
    cp = &api;
    RamOption opt = {.choices = look_choices, .choice_count = ARRAY_SIZE(look_choices),
                         .value = 1, .on_change = set_look};
    memcpy(slot, look_stock, sizeof(slot));
    set_look(&opt, NULL);
    assert(look_active == 1 && cp_writes == 1);
    /* Fixture starts from identity; verify a coefficient independently. */
    assert(slot[0] == -92 && slot[1] == -9 && slot[2] == -27);
    opt.value = 2;
    partial = 1;
    set_look(&opt, NULL);
    assert(opt.value == 1 && look_active == 1 && cp_writes == 3 && slot[0] == -92);
    opt.value = 2;
    set_look(&opt, NULL);
    assert(look_active == 2 && slot[0] == -275);
    opt.value = 0;
    set_look(&opt, NULL);
    assert(look_active == 0 && memcmp(slot, look_stock, sizeof(slot)) == 0);
    registry_ok = 0;
    opt.value = 1;
    set_look(&opt, NULL);
    assert(!opt.on_change && cp_writes == 5);
}
#endif

int main(void)
{
    static const RamAccess api = {.memory_read = ap_read, .memory_patch = ap_patch};
    ram = &api;
    appfw = 0x100000;
    RamOption opt = options[0];
    opt.value = 1;
    set_raw(&opt, NULL);
    assert(raw_state() == 1 && writes == ARRAY_SIZE(raw_sites));
    opt.value = 0;
    set_raw(&opt, NULL);
    assert(raw_state() == 0);
    for (unsigned i = 1; i <= ARRAY_SIZE(raw_sites); ++i) {
        fail_at = writes + i;
        opt.value = 1;
        set_raw(&opt, NULL);
        assert(raw_state() == 0 && opt.value == 0 && opt.on_change);
    }
    fail_at = writes + 1;
    no_rollback = 1;
    opt.value = 1;
    set_raw(&opt, NULL);
    assert(raw_state() == -1 && !opt.on_change);
#ifdef FX30_LOOK_PROFILE
    test_looks();
#endif
}
