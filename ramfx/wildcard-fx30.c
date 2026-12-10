#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <fcntl.h>
#include <link.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))

enum { RAM_OK, RAM_CONFLICT, RAM_IO };
typedef struct {
    int (*memory_read)(uintptr_t, void *, size_t);
    int (*memory_patch)(uintptr_t, const void *, const void *, size_t);
} RamAccess;
typedef struct {
    int (*read)(uint64_t, void *, size_t);
    int (*patch)(uint64_t, const void *, const void *, size_t);
} ColorAccess;
typedef struct RamOption {
    const char *label;
    const char *const *choices;
    size_t choice_count;
    int value;
    void (*on_change)(struct RamOption *, void *);
} RamOption;

static const RamAccess *ram;
static uintptr_t appfw;
static const uint32_t raw_sites[] = {
    0x37e0894, 0x37e089c, 0x37e08a4,
    0x440687a, 0x44072d2, 0x4407372,
    0x43eb05a, 0x43eb0f2, 0x43eb352,
    0x43f442a, 0x43f44c2, 0x43f4722,
    0x43f4852, 0x43f48ea, 0x43f4b4a,
};

static const char *const raw_choices[] = {"Stock", "Three RAW types"};
static const char *const locked_choices[] = {"Unknown - cold restart"};

static void lock_option(RamOption *opt)
{
    opt->choices = locked_choices;
    opt->choice_count = 1;
    opt->value = 0;
    opt->on_change = NULL;
}

#ifndef FX30_TEST
static int read_bytes(uintptr_t address, const void *expected, size_t len)
{
    uint8_t bytes[24];
    return len <= sizeof(bytes) &&
           ram->memory_read(address, bytes, len) == RAM_OK &&
           memcmp(bytes, expected, len) == 0;
}

static int find_appfw(struct dl_phdr_info *info, size_t size, void *arg)
{
    (void)size;
    (void)arg;
    const char *name = strrchr(info->dlpi_name, '/');
    if (strcmp(name ? name + 1 : info->dlpi_name, "appFw.so") != 0)
        return 0;

    if (info->dlpi_phnum == 6)
        appfw = info->dlpi_addr;
    return 1;
}

static int appfw_matches(void)
{
    static const uint8_t entry[] = {
        0xfd, 0x7b, 0xbf, 0xa9, 0xfd, 0x03, 0x00, 0x91,
        0x28, 0xde, 0x4e, 0x94, 0x41, 0x4d, 0x82, 0xd2,
        0xfd, 0x7b, 0xc1, 0xa8, 0xc0, 0x03, 0x5f, 0xd6,
    };
    static const uint32_t params[] = {0x387, 0x38d, 0x393};
    static const uint32_t row_ids[] = {0xa, 0xb, 0xf, 0x26, 0x27, 0x2b, 0x42, 0x43, 0x47};

    if (!appfw || !read_bytes(appfw + 0x1594ab0, entry, sizeof(entry)))
        return 0;
    for (size_t i = 0; i < ARRAY_SIZE(params); ++i) {
        if (!read_bytes(appfw + raw_sites[i] - 4, &params[i], sizeof(params[i])) ||
            !read_bytes(appfw + raw_sites[3 + i] + 0x12, &params[i], sizeof(params[i])))
            return 0;
    }
    for (size_t i = 0; i < ARRAY_SIZE(row_ids); ++i) {
        if (!read_bytes(appfw + raw_sites[6 + i] - 0x22, &row_ids[i], sizeof(row_ids[i])) ||
            !read_bytes(appfw + raw_sites[6 + i] + 0x22, &params[i / 3], sizeof(params[0])))
            return 0;
    }
    return 1;
}
#endif

static int raw_state(void)
{
    uint8_t first = 0;
    for (size_t i = 0; i < ARRAY_SIZE(raw_sites); ++i) {
        uint8_t current;
        if (ram->memory_read(appfw + raw_sites[i], &current, 1) != RAM_OK ||
            current > 1 || (i && current != first))
            return -1;
        first = current;
    }
    return first;
}

static void set_raw(RamOption *opt, void *user)
{
    (void)user;
    int state = raw_state();
    if (state < 0) {
        lock_option(opt);
        return;
    }
    if (opt->value < 0 || opt->value >= (int)ARRAY_SIZE(raw_choices)) {
        opt->value = state;
        return;
    }
    const uint8_t before = (uint8_t)state, after = (uint8_t)opt->value;
    if (after == before)
        return;

    size_t attempted = 0;
    int status = RAM_OK;
    /* Publish support last when enabling, and withdraw it first when disabling. */
    while (attempted < ARRAY_SIZE(raw_sites)) {
        size_t i = after ? ARRAY_SIZE(raw_sites) - 1 - attempted : attempted;
        ++attempted;
        status = ram->memory_patch(appfw + raw_sites[i], &before, &after, 1);
        if (status != RAM_OK)
            break;
    }
    if (status == RAM_OK && raw_state() == after)
        return;

    while (attempted) {
        --attempted;
        size_t i = after ? ARRAY_SIZE(raw_sites) - 1 - attempted : attempted;
        /* Do not overwrite a third party's unexpected value. */
        (void)ram->memory_patch(appfw + raw_sites[i], &after, &before, 1);
    }
    if (raw_state() == before)
        opt->value = before;
    else
        lock_option(opt);
}

#ifdef FX30_LOOK_PROFILE
#include FX30_LOOK_PROFILE

#define LMAT_REGISTRY_VA 0x00c73248u
#define LMAT_ID 0x02a4000du
#define LMAT_DATA_VA 0x013298c8u
#define LMAT_DATA_SIZE 0x7000u
#define MATRIX_COUNT 48u
#define MATRIX_COEFFS 6u
#define SLOT_SIZE (MATRIX_COUNT * MATRIX_COEFFS * sizeof(int16_t))

_Static_assert(sizeof(look_stock) == SLOT_SIZE, "wrong Lmat preimage length");
_Static_assert(LOOK_SLOT_VA >= LMAT_DATA_VA &&
               LOOK_SLOT_VA <= LMAT_DATA_VA + LMAT_DATA_SIZE - SLOT_SIZE &&
               LOOK_SLOT_VA % 2 == 0, "Lmat slot outside FX30 table");

static const ColorAccess *cp;
static const char *const look_choices[] = {"Stock", "Soft Color", "Muted Color"};
static int16_t look_current[MATRIX_COUNT * MATRIX_COEFFS];
static int16_t look_expected[MATRIX_COUNT * MATRIX_COEFFS];
static int16_t look_target[MATRIX_COUNT * MATRIX_COEFFS];
static uint8_t look_active;

/* Lmat stores the negated off-diagonal coefficients; each Q10 row sums to 1024.
 * Left-compose a luma-preserving desaturation matrix with stock calibration. */
static int build_look(unsigned mode, int16_t *out)
{
    if (mode == 0) {
        memcpy(out, look_stock, sizeof(look_stock));
        return 1;
    }
    if (mode >= ARRAY_SIZE(look_choices))
        return 0;
    static const int luma[] = {218, 732, 74};
    static const int retain[] = {1024, 896, 640};
    int mix = 1024 - retain[mode];
    for (size_t s = 0; s < MATRIX_COUNT; ++s) {
        const int16_t *c = look_stock + s * MATRIX_COEFFS;
        const int m[3][3] = {
            {1024 + c[0] + c[1], -c[0], -c[1]},
            {-c[2], 1024 + c[2] + c[3], -c[3]},
            {-c[4], -c[5], 1024 + c[4] + c[5]},
        };
        size_t k = s * MATRIX_COEFFS;
        for (size_t r = 0; r < 3; ++r)
            for (size_t col = 0; col < 3; ++col) {
                if (r == col)
                    continue;
                int64_t v = -(int64_t)retain[mode] * 1024 * m[r][col];
                for (size_t j = 0; j < 3; ++j)
                    v -= (int64_t)mix * luma[j] * m[j][col];
                v = v >= 0 ? (v + 524288) / 1048576 : -((-v + 524288) / 1048576);
                if (v < INT16_MIN || v > INT16_MAX)
                    return 0;
                out[k++] = (int16_t)v;
            }
    }
    return 1;
}

static int look_matches(const int16_t *expected)
{
    return cp->read(LOOK_SLOT_VA, look_current, SLOT_SIZE) == RAM_OK &&
           memcmp(look_current, expected, SLOT_SIZE) == 0;
}

static int look_has_partial_write(void)
{
    const uint8_t *current = (const uint8_t *)look_current;
    const uint8_t *before = (const uint8_t *)look_expected;
    const uint8_t *after = (const uint8_t *)look_target;
    for (size_t i = 0; i < SLOT_SIZE; ++i) {
        if (current[i] != before[i] && current[i] != after[i])
            return 0;
    }
    return 1;
}

static int look_registry_matches(void)
{
    const uint32_t expected[] = {LMAT_ID, LMAT_DATA_VA, LMAT_DATA_SIZE};
    uint32_t actual[ARRAY_SIZE(expected)];
    return cp->read(LMAT_REGISTRY_VA, actual, sizeof(actual)) == RAM_OK &&
           memcmp(actual, expected, sizeof(actual)) == 0;
}

static void set_look(RamOption *opt, void *user)
{
    (void)user;
    unsigned next = (unsigned)opt->value;
    if (!look_registry_matches() || !build_look(look_active, look_expected) ||
        !look_matches(look_expected)) {
        lock_option(opt);
        return;
    }
    if (next == look_active)
        return;
    if (!build_look(next, look_target)) {
        opt->value = look_active;
        return;
    }
    int rc = cp->patch(LOOK_SLOT_VA, look_expected, look_target, SLOT_SIZE);
    if (look_matches(look_target)) {
        look_active = (uint8_t)next;
        return;
    }
    if (rc == RAM_IO &&
        cp->read(LOOK_SLOT_VA, look_current, SLOT_SIZE) == RAM_OK &&
        look_has_partial_write())
        (void)cp->patch(LOOK_SLOT_VA, look_current, look_expected, SLOT_SIZE);
    if (look_matches(look_expected))
        opt->value = look_active;
    else
        lock_option(opt);
}
#endif

#ifndef FX30_TEST
static const char *const no_look_choices[] = {"Unavailable: CP slot not verified"};
#endif
static RamOption options[] = {
    {.label = "RAW menu (RAM)",
     .choices = raw_choices, .choice_count = ARRAY_SIZE(raw_choices), .on_change = set_raw},
#ifndef FX30_TEST
    {.label = "Color filter (RAM)",
     .choices = no_look_choices, .choice_count = ARRAY_SIZE(no_look_choices)},
#endif
};

#ifndef FX30_TEST
#define REQUEST "/tmp/fx30-wildcard.request"
#define RESPONSE "/tmp/fx30-wildcard.status"
static int memfd;

static int self_read(uintptr_t addr, void *out, size_t len)
{
    return pread(memfd, out, len, (off_t)addr) == (ssize_t)len ? RAM_OK : RAM_IO;
}

static int self_patch(uintptr_t addr, const void *before, const void *after, size_t len)
{
    uint8_t checked;
    if (len != 1 || self_read(addr, &checked, len) != RAM_OK)
        return RAM_IO;
    if (checked != *(const uint8_t *)before)
        return RAM_CONFLICT;
    return pwrite(memfd, after, len, (off_t)addr) == (ssize_t)len ? RAM_OK : RAM_IO;
}

static void publish(const char *result)
{
    FILE *f = fopen(RESPONSE ".new", "w");
    if (!f)
        return;
    int ok = fprintf(f, "Wildcard FX30: %s\n", result) >= 0;
    for (size_t i = 0; i < ARRAY_SIZE(options); ++i) {
        RamOption *opt = &options[i];
        if (fprintf(f, "%s: %s\n", opt->label, opt->choices[opt->value]) < 0)
            ok = 0;
    }
    if (fclose(f) == 0 && ok)
        (void)rename(RESPONSE ".new", RESPONSE);
}

static void *wildcard_worker(void *unused)
{
    (void)unused;
    static const RamAccess access = {self_read, self_patch};
    ram = &access;
    memfd = open("/proc/self/mem", O_RDWR | O_CLOEXEC);
    if (memfd < 0) {
        lock_option(&options[0]);
        publish("Cannot open AP memory");
        return NULL;
    }
    for (unsigned i = 0; i < 600 && !appfw; ++i) {
        dl_iterate_phdr(find_appfw, NULL);
        if (!appfw)
            usleep(100000);
    }
    int state = appfw_matches() ? raw_state() : -1;
    if (state < 0) {
        lock_option(&options[0]);
        publish("Unsupported AP layout or RAW preimage");
        close(memfd);
        return NULL;
    }
    options[0].value = state;
    publish("Ready");
    fprintf(stderr, "FX30_WILDCARD_READY\n");
    for (;;) {
        FILE *f = fopen(REQUEST, "r");
        if (f) {
            char cmd[16] = {0};
            int valid = fgets(cmd, sizeof(cmd), f) && fgetc(f) == EOF && !ferror(f);
            fclose(f);
            const char *result = "Invalid request";
            if (valid && strcmp(cmd, "status\n") == 0) {
                result = "Status";
            } else if (valid && (strcmp(cmd, "raw-on\n") == 0 || strcmp(cmd, "raw-off\n") == 0)) {
                RamOption *opt = &options[0];
                int wanted = strcmp(cmd, "raw-on\n") == 0;
                if (opt->on_change) {
                    opt->value = wanted;
                    opt->on_change(opt, NULL);
                }
                result = !opt->on_change ? "RAW locked" :
                         opt->value == wanted ? "RAW verified" : "RAW change rolled back";
            }
            publish(result);
            (void)unlink(REQUEST);
        }
        usleep(150000);
    }
}

__attribute__((constructor)) static void wildcard_init(void)
{
    char exe[256];
    ssize_t n = readlink("/proc/self/exe", exe, sizeof(exe) - 1);
    if (n < 0)
        return;
    exe[n] = '\0';
    const char *name = strrchr(exe, '/');
    if (!name || strcmp(name + 1, "im.elf") != 0)
        return;
    pthread_t thread;
    if (pthread_create(&thread, NULL, wildcard_worker, NULL) == 0)
        pthread_detach(thread);
}
#endif
