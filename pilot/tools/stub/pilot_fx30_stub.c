/*
 * Minimal pilot_fx30.so stub for QEMU verification of the official
 * Pilot-fx30 DT_INIT hook chain (targets/fx30/patch.json).
 *
 * Proves: island dlopens /usr/lib/pilot_fx30.so -> constructor runs ->
 * evidence file appears in guest. Zero libc dependency (raw svc only),
 * so the glibc-version symbol trap cannot break loading.
 *
 * Build: build-stub.sh (aarch64-linux-gnu-gcc, -nostdlib)
 */

typedef long s64;

#define SYS_openat 56
#define SYS_close  57
#define SYS_write  64

#define AT_FDCWD (-100)
#define O_WRONLY 1
#define O_CREAT  0100
#define O_TRUNC  01000

static inline s64 svc4(s64 nr, s64 a, s64 b, s64 c, s64 d) {
    register s64 x0 asm("x0") = a;
    register s64 x1 asm("x1") = b;
    register s64 x2 asm("x2") = c;
    register s64 x3 asm("x3") = d;
    register s64 x8 asm("x8") = nr;
    asm volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x8) : "memory");
    return x0;
}

static s64 ustrlen(const char *s) {
    s64 n = 0;
    while (s[n]) n++;
    return n;
}

static void evidence(const char *path, const char *msg) {
    s64 fd = svc4(SYS_openat, AT_FDCWD, (s64)path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) return;
    svc4(SYS_write, fd, (s64)msg, ustrlen(msg), 0);
    svc4(SYS_close, fd, 0, 0, 0);
}

/* Process-global marker: the island probes dlsym(NULL, this) before dlopen
 * to avoid double-loading. RTLD_GLOBAL puts it in the global scope. */
volatile unsigned int pilot_fx30_v1_marker = 0x46583330; /* 'FX30' */

/* ABI surface of the real framework. Not called by the island itself;
 * if anything ever invokes it, record that too. */
int pilot_fx30_v1_on_mount(void) {
    evidence("/tmp/pilot-fx30-stub-onmount.txt", "PILOT_FX30_STUB_ON_MOUNT\n");
    return 0;
}

static void stub_init(void) {
    evidence("/tmp/pilot-fx30-stub-ready.txt", "PILOT_FX30_STUB_ALIVE\n");
}

/* ld.so runs DT_INIT_ARRAY at dlopen time even without libc. */
__attribute__((section(".init_array"), used))
static void (*const init_array_entry)(void) = stub_init;
