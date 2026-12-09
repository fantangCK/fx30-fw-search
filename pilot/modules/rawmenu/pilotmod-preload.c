/* pilotmod-preload.c v5 — thread-polling design (v3 architecture, which was
 * innocent) + .symver forcing to glibc 2.17 so camera glibc 2.25 can load it.
 * Root cause of all previous failures: symbols bound to GLIBC_2.34 at link
 * time (modern glibc merged pthread/dl into libc) -> camera linker refused
 * to load the .so at all, bootin.elf died before main.
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <unistd.h>

/* force ancient symbol versions — camera glibc is 2.25 */
__asm__(".symver pthread_create,pthread_create@GLIBC_2.17");
__asm__(".symver pthread_detach,pthread_detach@GLIBC_2.17");

static const struct { uint32_t off; uint8_t val; } PATCHES[] = {
    { 0x37e0894, 1 }, { 0x37e089c, 1 }, { 0x37e08a4, 1 },
    { 0x43f687a, 1 }, { 0x43f72d2, 1 }, { 0x43f7372, 1 },
    { 0x43db05a, 1 }, { 0x43db0f2, 1 }, { 0x43db352, 1 },
    { 0x43e442a, 1 }, { 0x43e44c2, 1 }, { 0x43e4722, 1 },
    { 0x43e4852, 1 }, { 0x43e48ea, 1 }, { 0x43e4b4a, 1 },
};
#define NPATCHES (sizeof(PATCHES) / sizeof(PATCHES[0]))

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

static int patch_byte(int mfd, uintptr_t addr, uint8_t val) {
    uint8_t cur = 0xff;
    if (pread(mfd, &cur, 1, (off_t)addr) != 1) return 0;
    if (cur == val) return 1;          /* already in target state */
    if (cur != 0x00) return 0;         /* pre-image mismatch: refuse, retry later */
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
    for (int i = 0; i < 1200; i++) {
        uintptr_t base = find_appfw_base();
        if (base) {
            int done = 0;
            for (size_t k = 0; k < NPATCHES; k++)
                if (patch_byte(mfd, base + PATCHES[k].off, PATCHES[k].val))
                    done++;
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
