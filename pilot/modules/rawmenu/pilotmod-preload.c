/* pilotmod-preload.c v2 — hardened: im.elf-only activation, checkpoint logging,
 * single-region mprotect, per-byte write logging. */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

static const struct { uint32_t off; uint8_t val; } PATCHES[] = {
    { 0x37e0894, 1 }, { 0x37e089c, 1 }, { 0x37e08a4, 1 },
    { 0x43f687a, 1 }, { 0x43f72d2, 1 }, { 0x43f7372, 1 },
    { 0x43db05a, 1 }, { 0x43db0f2, 1 }, { 0x43db352, 1 },
    { 0x43e442a, 1 }, { 0x43e44c2, 1 }, { 0x43e4722, 1 },
    { 0x43e4852, 1 }, { 0x43e48ea, 1 }, { 0x43e4b4a, 1 },
};
#define NPATCHES (sizeof(PATCHES) / sizeof(PATCHES[0]))
#define PATCH_LO 0x37e0894u
#define PATCH_HI 0x43e4b4au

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
        if (start != 0 && offset == 0) {
            base = (uintptr_t)start;
            break;
        }
    }
    fclose(f);
    return base;
}

static int is_imelf(void) {
    char buf[256];
    ssize_t n = readlink("/proc/self/exe", buf, sizeof(buf) - 1);
    if (n <= 0) return 0;
    buf[n] = 0;
    fprintf(stderr, "PILOTMOD_EXE:%s\n", buf);
    return strstr(buf, "im.elf") != NULL;
}

static void *pilot_worker(void *arg) {
    (void)arg;
    fprintf(stderr, "PILOTMOD_WORKER_START\n");
    for (int i = 0; i < 600; i++) {
        uintptr_t base = find_appfw_base();
        if (base) {
            fprintf(stderr, "PILOTMOD_BASE:%lx\n", (unsigned long)base);
            /* 一次性 mprotect 覆盖全部目标页范围 */
            uintptr_t lo = (base + PATCH_LO) & ~(uintptr_t)4095;
            uintptr_t hi = ((base + PATCH_HI) & ~(uintptr_t)4095) + 4096;
            size_t len = hi - lo;
            if (mprotect((void *)lo, len, PROT_READ | PROT_WRITE) != 0) {
                fprintf(stderr, "PILOTMOD_MPROTECT_FAIL lo=%lx len=%zx\n",
                        (unsigned long)lo, len);
                return NULL;
            }
            fprintf(stderr, "PILOTMOD_MPROTECT_OK len=%zx\n", len);
            int done = 0;
            for (size_t k = 0; k < NPATCHES; k++) {
                uintptr_t addr = base + PATCHES[k].off;
                *(volatile uint8_t *)addr = PATCHES[k].val;
                done++;
                fprintf(stderr, "PILOTMOD_W%d ok\n", done);
            }
            fprintf(stderr, "PILOTMOD_PATCHED n=%d/%zu base=%lx\n", done, NPATCHES, (unsigned long)base);
            return NULL;
        }
        usleep(100000);
    }
    fprintf(stderr, "PILOTMOD_TIMEOUT\n");
    return NULL;
}

__attribute__((constructor)) static void pilot_init(void) {
    fprintf(stderr, "PILOTMOD_CTOR\n");
    if (!is_imelf()) {
        fprintf(stderr, "PILOTMOD_SKIP_NOT_IMELF\n");
        return;
    }
    pthread_t t;
    if (pthread_create(&t, NULL, pilot_worker, NULL) == 0) {
        pthread_detach(t);
        fprintf(stderr, "PILOTMOD_THREAD_OK\n");
    } else {
        fprintf(stderr, "PILOTMOD_THREAD_FAIL\n");
    }
}
