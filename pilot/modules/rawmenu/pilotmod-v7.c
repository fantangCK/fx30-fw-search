/* pilotmod-v7.c — v6 patching + menu-structure reconnaissance instrument.
 * Stage A (this build): read-only. After RAW patch completes, scans own memory
 * for menu row-list structures and dumps them to im.log for offline analysis.
 * Zero menu-structure writes -> zero crash risk while mapping the format.
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>

__asm__(".symver pthread_create,pthread_create@GLIBC_2.17");
__asm__(".symver pthread_detach,pthread_detach@GLIBC_2.17");

#define RW_SEG_FILEOFF 0x3d13d38u
#define RW_SEG_BIAS    0x10000u

static const struct { uint32_t off; uint8_t val; } PATCHES[] = {
    { 0x37e0894, 1 }, { 0x37e089c, 1 }, { 0x37e08a4, 1 },
    { 0x43f687a, 1 }, { 0x43f72d2, 1 }, { 0x43f7372, 1 },
    { 0x43db05a, 1 }, { 0x43db0f2, 1 }, { 0x43db352, 1 },
    { 0x43e442a, 1 }, { 0x43e44c2, 1 }, { 0x43e4722, 1 },
    { 0x43e4852, 1 }, { 0x43e48ea, 1 }, { 0x43e4b4a, 1 },
};
#define NPATCHES (sizeof(PATCHES) / sizeof(PATCHES[0]))

static uint32_t mem_offset(uint32_t fileoff) {
    if (fileoff >= RW_SEG_FILEOFF) return fileoff + RW_SEG_BIAS;
    return fileoff;
}

static unsigned long long hexparse(const char *s) {
    unsigned long long v = 0;
    for (; *s; s++) {
        char c = *s;
        unsigned d;
        if (c >= '0' && c <= '9') d = (unsigned)(c - '0');
        else if (c >= 'a' && c <= 'f') d = (unsigned)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F') d = (unsigned)(c - 'A' + 10);
        else break;
        v = (v << 4) | d;
    }
    return v;
}

/* scan maps for lines containing needle; cb per line */
static int maps_scan(const char *needle, uintptr_t *out_start, int maxn, uintptr_t *out_end) {
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    int n = 0;
    while (fgets(line, sizeof(line), f) && n < maxn) {
        if (!strstr(line, needle)) continue;
        unsigned long long start = hexparse(line);
        char *dash = strchr(line, '-');
        unsigned long long end = dash ? hexparse(dash + 1) : 0;
        out_start[n] = (uintptr_t)start;
        if (out_end) out_end[n] = (uintptr_t)end;
        n++;
    }
    fclose(f);
    return n;
}

static uintptr_t find_appfw_base(void) {
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f) return 0;
    char line[512];
    uintptr_t base = 0;
    while (fgets(line, sizeof(line), f)) {
        if (!strstr(line, "appFw.so")) continue;
        unsigned long long start = hexparse(line);
        char *dash = strchr(line, '-');
        if (!dash) continue;
        char *sp = strchr(dash, ' ');
        if (!sp) continue;
        while (*sp == ' ') sp++;
        char *sp2 = strchr(sp, ' ');
        if (!sp2) continue;
        while (*sp2 == ' ') sp2++;
        unsigned long long offset = hexparse(sp2);
        if (start != 0 && offset == 0) { base = (uintptr_t)start; break; }
    }
    fclose(f);
    return base;
}

static int is_imelf(void) {
    char buf[256];
    ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
    if (n <= 0) return 0;
    buf[n] = 0;
    return strstr(buf, "im.elf") != NULL;
}

static int patch_byte(int mfd, uintptr_t addr, uint8_t val) {
    uint8_t cur = 0xff;
    if (pread(mfd, &cur, 1, (off_t)addr) != 1) return 0;
    if (cur == val) return 1;
    if (cur != 0x00) return 0;
    if (pwrite(mfd, &val, 1, (off_t)addr) != 1) return 0;
    uint8_t chk = 0xff;
    if (pread(mfd, &chk, 1, (off_t)addr) != 1) return 0;
    return chk == val;
}

/* ---- reconnaissance: dump u32-id-array candidates from appFw RW + heap ----
 * a row-list candidate = 4+ consecutive u32 in [0x100,0x600) allowing zero gaps,
 * we log compact runs: addr, then up to 32 u32 values. */
static void recon_scan(int mfd, uintptr_t lo, uintptr_t hi) {
    uint32_t buf[4096];
    for (uintptr_t p = lo; p < hi && p + sizeof(buf) > p; p += sizeof(buf)) {
        ssize_t n = pread(mfd, buf, sizeof(buf), (off_t)p);
        if (n <= 0) continue;
        int run_start = -1;
        for (int i = 0; i < n / 4; i++) {
            uint32_t v = buf[i];
            int is_id = (v >= 0x100 && v < 0x600);
            if (is_id && run_start < 0) run_start = i;
            if (!is_id && run_start >= 0) {
                int len = i - run_start;
                if (len >= 4) {
                    fprintf(stderr, "RECON_RUN @%lx len%d:", p + run_start * 4, len);
                    for (int k = run_start; k < run_start + len && k < run_start + 32; k++)
                        fprintf(stderr, " %x", buf[k]);
                    fprintf(stderr, "\n");
                }
                run_start = -1;
            }
        }
    }
}

static void *pilot_worker(void *arg) {
    (void)arg;
    fprintf(stderr, "PILOTMOD_WORKER_START\n");
    int mfd = open("/proc/self/mem", O_RDWR);
    if (mfd < 0) { fprintf(stderr, "PILOTMOD_MEM_OPEN_FAIL\n"); return NULL; }
    int patched = 0;
    uintptr_t base = 0;
    for (int i = 0; i < 1200 && !patched; i++) {
        base = find_appfw_base();
        if (base) {
            int done = 0;
            for (size_t k = 0; k < NPATCHES; k++)
                if (patch_byte(mfd, base + mem_offset(PATCHES[k].off), PATCHES[k].val))
                    done++;
            if (done == (int)NPATCHES) {
                fprintf(stderr, "PILOTMOD_PATCHED n=%d/%zu base=%lx iter=%d\n",
                        done, NPATCHES, (unsigned long)base, i);
                patched = 1;
            }
        }
        if (!patched) usleep(50000);
    }
    if (!patched) { fprintf(stderr, "PILOTMOD_TIMEOUT\n"); close(mfd); return NULL; }

    /* wait for menu system to fully build its runtime structures */
    usleep(15000000);   /* 15s after patch */

    /* recon: scan appFw RW mappings + heap for u32 id arrays */
    fprintf(stderr, "RECON_BEGIN\n");
    uintptr_t starts[64], ends[64];
    int nm = maps_scan("appFw.so", starts, 64, ends);
    for (int i = 0; i < nm; i++) {
        if (ends[i] - starts[i] < (1 << 20)) continue;
        fprintf(stderr, "RECON_VMA appFw %lx-%lx\n",
                (unsigned long)starts[i], (unsigned long)ends[i]);
        recon_scan(mfd, starts[i], ends[i]);
    }
    int nh = maps_scan("[heap]", starts, 64, ends);
    for (int i = 0; i < nh; i++) {
        fprintf(stderr, "RECON_VMA heap %lx-%lx\n",
                (unsigned long)starts[i], (unsigned long)ends[i]);
        recon_scan(mfd, starts[i], ends[i]);
    }
    fprintf(stderr, "RECON_END\n");
    close(mfd);
    return NULL;
}

__attribute__((constructor)) static void pilot_init(void) {
    if (!is_imelf()) return;
    fprintf(stderr, "PILOTMOD_CTOR\n");
    pthread_t t;
    if (pthread_create(&t, NULL, pilot_worker, NULL) == 0) {
        pthread_detach(t);
        fprintf(stderr, "PILOTMOD_THREAD_OK\n");
    }
}
