/* pilotmod-preload.c v6 — v5 + correct file-offset→memory-address translation.
 *
 * appFw.so program headers:
 *   LOAD R E  p_offset=0x0       p_vaddr=0x0        -> memaddr = base + fileoff
 *   LOAD RW   p_offset=0x3d13d38 p_vaddr=0x3d23d38  -> memaddr = base + fileoff + 0x10000
 * All descriptor/visibility bytes (0x43xxxxx) are in the RW segment: +0x10000.
 * Support-table bytes (0x37e08xx) are in the text segment: no adjustment.
 * v3/v5 wrote 64KB away from the real bytes -> pre-image mismatch -> timeout
 * (and risked corrupting unrelated memory when validation was absent).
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
    return strstr(buf, "im.elf") != NULL;
}

/* returns 1 if byte verified in target state, 0 otherwise.
 * logs first-seen pre-image values once for diagnosis. */
static int patch_byte(int mfd, uintptr_t addr, uint8_t val, int logidx) {
    uint8_t cur = 0xff;
    if (pread(mfd, &cur, 1, (off_t)addr) != 1) return 0;
    if (cur == val) return 1;
    if (logidx >= 0)
        fprintf(stderr, "PILOTMOD_PREIMAGE idx=%d addr=%lx cur=%02x\n",
                logidx, (unsigned long)addr, cur);
    if (cur != 0x00) return 0;
    if (pwrite(mfd, &val, 1, (off_t)addr) != 1) return 0;
    uint8_t chk = 0xff;
    if (pread(mfd, &chk, 1, (off_t)addr) != 1) return 0;
    return chk == val;
}

static void *pilot_worker(void *arg) {
    (void)arg;
    fprintf(stderr, "PILOTMOD_WORKER_START\n");
    int mfd = open("/proc/self/mem", O_RDWR);
    if (mfd < 0) {
        fprintf(stderr, "PILOTMOD_MEM_OPEN_FAIL\n");
        return NULL;
    }
    int logged = 0;
    for (int i = 0; i < 1200; i++) {
        uintptr_t base = find_appfw_base();
        if (base) {
            int done = 0;
            for (size_t k = 0; k < NPATCHES; k++) {
                int lg = -1;
                if (!logged && i == 0) lg = (int)k;   /* log preimages once */
                if (patch_byte(mfd, base + mem_offset(PATCHES[k].off),
                               PATCHES[k].val, lg))
                    done++;
            }
            if (!logged && i == 0) logged = 1;
            if (done == (int)NPATCHES) {
                fprintf(stderr, "PILOTMOD_PATCHED n=%d/%zu base=%lx iter=%d\n",
                        done, NPATCHES, (unsigned long)base, i);
                close(mfd);
                return NULL;
            }
        }
        usleep(50000);
    }
    fprintf(stderr, "PILOTMOD_TIMEOUT\n");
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
    } else {
        fprintf(stderr, "PILOTMOD_THREAD_FAIL\n");
    }
}
