/*
 * cp-probe.c -- FX30 CL-2 verification: Sony DMA bounce channel + CP VA scan.
 *
 * Read-only probe. Loads inside im.elf via LD_PRELOAD (same harness as the
 * RAMFX menu). Waits for libsencore.so to appear in the process, resolves
 * dmm_alloc/dmm_free/sen_dma_transfer, allocates a 4KB DMA bounce buffer,
 * maps it through /dev/mem, then scans the CP VA space in 2048-byte chunks:
 *   - logs which regions are readable (transition lines only)
 *   - tests each readable page for the cpapp-b.bin gamma landmark and for
 *     white-preserving Q10 matrix grids (row sums ~1024)
 * All output goes to stderr (-> /tmp/im.log -> navdriver IMLOG channel).
 *
 * ZERO writes to CP memory. ZERO code patching. The DMA channel is Sony's
 * own: the same calls the stock ISP pipeline uses constantly.
 */
#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include <stdio.h>
#include <stdarg.h>
#include <string.h>
#include <stdlib.h>
#include <stdint.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include <sys/mman.h>
#include <dlfcn.h>

typedef uint64_t (*fn_dmm_alloc_t)(uint32_t size, uint32_t *handle);
typedef uint64_t (*fn_dmm_free_t)(uint32_t handle);
typedef uint32_t (*fn_sen_dma_t)(uint32_t dir, uint64_t src, uint64_t dst, uint32_t size);

#define CP_PAGE      4096U
#define CP_CHUNK     2048U
#define SCAN_LO      0x000c0000U
#define SCAN_HI      0x03400000U
#define RAM_LO       0x400000000ULL
#define RAM_HI       0x500000000ULL

/* gamma landmark: cpapp-b.bin file offset 0xce6400, a perfectly incrementing
 * u16 monotone curve (0x158,0x159,0x15a...). Near-impossible false positive. */
static const uint8_t GAMMA_MARK[32] = {
    0x58,0x01,0x59,0x01,0x5a,0x01,0x5b,0x01,0x5c,0x01,0x5d,0x01,0x6e,0x01,0x5f,0x01,
    0x60,0x01,0x61,0x01,0x62,0x01,0x63,0x01,0x64,0x01,0x65,0x01,0x66,0x01,0x67,0x01
};

static fn_dmm_alloc_t g_dmm_alloc;
static fn_dmm_free_t  g_dmm_free;
static fn_sen_dma_t   g_sen_dma;
static uint8_t       *g_buf;
static uint64_t       g_phys;

static void logln(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
static void logln(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "FX30_CP_PROBE ");
    vfprintf(stderr, fmt, ap);
    fprintf(stderr, "\n");
    va_end(ap);
}

/* hex parse without strtoull: modern glibc headers redirect it to
 * __isoc23_strtoull which the guest glibc 2.25 does not have. */
static uint64_t hexu64(const char **pp)
{
    uint64_t v = 0;
    const char *p = *pp;
    for (;;) {
        char c = *p;
        uint32_t d;
        if (c >= '0' && c <= '9')
            d = (uint32_t)(c - '0');
        else if (c >= 'a' && c <= 'f')
            d = (uint32_t)(c - 'a' + 10);
        else if (c >= 'A' && c <= 'F')
            d = (uint32_t)(c - 'A' + 10);
        else
            break;
        v = (v << 4) | d;
        p++;
    }
    *pp = p;
    return v;
}

/* find base offset of a mapped file substring in /proc/self/maps.
 * returns the vaddr of the FIRST r-xp mapping of the lib, and its file offset. */
static int find_exe_map(const char *suffix, uint64_t *out_start, uint64_t *out_off)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f)
        return 0;
    char line[512];
    int found = 0;
    while (fgets(line, sizeof(line), f)) {
        if (!strstr(line, suffix) || !strstr(line, "r-xp"))
            continue;
        /* manual parse avoids isoc23 sscanf/strtoull (absent in guest glibc) */
        const char *p = line;
        uint64_t start = hexu64(&p);
        if (*p != '-')
            continue;
        p++;
        uint64_t end = hexu64(&p);
        while (*p == ' ')
            p++;
        while (*p && *p != ' ')
            p++;
        while (*p == ' ')
            p++;
        uint64_t off = hexu64(&p);
        if (end > start) {
            *out_start = start;
            *out_off = off;
            found = 1;
            break;
        }
    }
    fclose(f);
    return found;
}

static int lib_present(const char *suffix)
{
    FILE *f = fopen("/proc/self/maps", "r");
    if (!f)
        return 0;
    char line[512];
    int found = 0;
    while (fgets(line, sizeof(line), f)) {
        if (strstr(line, suffix)) {
            found = 1;
            break;
        }
    }
    fclose(f);
    return found;
}

/* Resolve the three symbols. Prefer dlsym(NULL) (works when the lib is loaded
 * RTLD_GLOBAL); fall back to computing addresses from the r-xp mapping plus
 * the .dynsym vaddr (symbols verified in FX30 6.01 libsencore.so). */
static int resolve_symbols(void)
{
    g_dmm_alloc = (fn_dmm_alloc_t)dlsym(NULL, "_Z9dmm_allocjPj");
    g_dmm_free  = (fn_dmm_free_t)dlsym(NULL, "_Z8dmm_freej");
    g_sen_dma   = (fn_sen_dma_t)dlsym(NULL, "sen_dma_transfer");
    if (g_dmm_alloc && g_dmm_free && g_sen_dma) {
        logln("resolve ok via dlsym");
        return 1;
    }
    uint64_t start, off;
    if (!find_exe_map("libsencore.so", &start, &off)) {
        logln("resolve fail: no r-xp map of libsencore.so");
        return 0;
    }
    /* FX30 6.01 libsencore.so .dynsym vaddrs (readelf-verified). Valid while
     * the text segment vaddr equals its file offset, which holds here. */
    uint64_t base = start - off;
    if (!g_dmm_alloc) g_dmm_alloc = (fn_dmm_alloc_t)(base + 0xecd0);
    if (!g_dmm_free)  g_dmm_free  = (fn_dmm_free_t)(base + 0xeed4);
    if (!g_sen_dma)   g_sen_dma   = (fn_sen_dma_t)(base + 0x13c24);
    logln("resolve fallback maps base=%#lx alloc=%p dma=%p", base, (void *)g_dmm_alloc, (void *)g_sen_dma);
    return 1;
}

/* matrix grid test: scan a page for stride-9 i16 cells with row sums ~1024
 * and diagonal-dominant Q10 values. returns count of hits. */
static int matrix_hits_in_page(const uint8_t *page, uint32_t len)
{
    int hits = 0;
    const int16_t *a = (const int16_t *)page;
    uint32_t n = len / 2;
    for (uint32_t i = 0; i + 9 <= n; i++) {
        int32_t r0 = a[i] + a[i + 1] + a[i + 2];
        int32_t r1 = a[i + 3] + a[i + 4] + a[i + 5];
        int32_t r2 = a[i + 6] + a[i + 7] + a[i + 8];
        if (abs(r0 - 1024) < 120 && abs(r1 - 1024) < 120 && abs(r2 - 1024) < 120 &&
            a[i] > 500 && a[i] < 1700 && a[i + 4] > 500 && a[i + 4] < 1700 &&
            a[i + 8] > 500 && a[i + 8] < 1700)
            hits++;
    }
    return hits;
}

static void scan_cp(void)
{
    uint32_t readable_pages = 0, gamma_hits = 0, matrix_pages = 0;
    uint32_t region_start = 0;
    int in_region = 0;
    for (uint32_t va = SCAN_LO; va < SCAN_HI; va += CP_CHUNK) {
        memset(g_buf, 0xEE, CP_CHUNK);
        __sync_synchronize();
        uint32_t rc = g_sen_dma(0U, (uint64_t)va, g_phys, CP_CHUNK);
        __sync_synchronize();
        int readable = (rc == 0) && (g_buf[0] != 0xEE || g_buf[1] != 0xEE || g_buf[8] != 0xEE);
        if (readable) {
            readable_pages++;
            if (!in_region) {
                in_region = 1;
                region_start = va;
            }
            /* gamma landmark: simple scan */
            for (uint32_t i = 0; i + 32 <= CP_CHUNK; i += 2) {
                if (memcmp(g_buf + i, GAMMA_MARK, 32) == 0) {
                    logln("GAMMA landmark cp_va=%#x (+ %#x in page)", va + i, i);
                    gamma_hits++;
                    break;
                }
            }
            int mh = matrix_hits_in_page(g_buf, CP_CHUNK);
            if (mh >= 4) {
                logln("MATRIX grid page cp_va=%#x cells=%d", va, mh);
                matrix_pages++;
            }
        } else if (in_region) {
            in_region = 0;
            logln("region %#x..%#x readable (%u pages)", region_start, va - CP_CHUNK, (va - region_start) / CP_CHUNK);
        }
        if (((va - SCAN_LO) & 0xFFFFF) == 0 && va != SCAN_LO)
            logln("scan progress %#x readable_pages=%u gamma=%u matrix=%u", va, readable_pages, gamma_hits, matrix_pages);
        usleep(1000);
    }
    if (in_region)
        logln("region %#x..%#x readable", region_start, SCAN_HI - CP_CHUNK);
    logln("SCAN DONE readable_pages=%u gamma_hits=%u matrix_pages=%u", readable_pages, gamma_hits, matrix_pages);
}

static void *probe_worker(void *arg)
{
    (void)arg;
    logln("worker start, waiting for libsencore.so");
    int waited = 0;
    while (!lib_present("libsencore.so")) {
        usleep(500000);
        waited++;
        if (waited > 600) {
            logln("TIMEOUT waiting for libsencore.so");
            return NULL;
        }
    }
    logln("libsencore.so mapped after %ds, settling 10s", waited / 2);
    sleep(10);
    if (!resolve_symbols())
        return NULL;

    uint32_t handle = 0;
    g_phys = g_dmm_alloc(CP_PAGE, &handle);
    logln("dmm_alloc -> phys=%#lx handle=%u", g_phys, handle);
    if (!g_phys || (g_phys & 0x3F) || g_phys < RAM_LO || g_phys + CP_PAGE > RAM_HI) {
        logln("dmm_alloc REJECTED phys range");
        return NULL;
    }
    int fd = open("/dev/mem", O_RDWR | O_SYNC);
    if (fd < 0) {
        logln("open /dev/mem failed");
        g_dmm_free(handle);
        return NULL;
    }
    uint64_t lead = g_phys & 0xFFF;
    uint64_t maplen = (lead + CP_PAGE + 0xFFF) & ~0xFFFULL;
    void *raw = mmap(NULL, maplen, PROT_READ | PROT_WRITE, MAP_SHARED, fd, (off_t)(g_phys - lead));
    if (raw == MAP_FAILED) {
        logln("mmap failed");
        close(fd);
        g_dmm_free(handle);
        return NULL;
    }
    g_buf = (uint8_t *)raw + lead;
    logln("bounce buffer mapped, starting CP scan %#x..%#x", SCAN_LO, SCAN_HI);
    scan_cp();
    munmap(raw, maplen);
    close(fd);
    g_dmm_free(handle);
    logln("probe finished");
    return NULL;
}

__attribute__((constructor)) static void cp_probe_init(void)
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
    if (pthread_create(&thread, NULL, probe_worker, NULL) == 0)
        pthread_detach(thread);
}
