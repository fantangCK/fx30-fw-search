/*
 * pilot_fx30.so - Route A menu insertion payload for FX30 QEMU.
 * Runs inside im.elf at appFw DT_INIT time (before menu structures build).
 * Zero libc (raw svc only) - immune to glibc version trap.
 *
 * Insertion (wildmenu research, pilot/evidence/wildmenu/FINDINGS.md):
 *  - menu table: groups of hdr16{type,meta,cnt,0} + 20x24B slots {gid,sdesc,nsdesc}
 *  - target group cnt=2 gids 0xd0/0xd1 (setup>operation customize), static va 0x3d2bcc0
 *  - insert: clone slot0 desc (0x98B) into group spare tail, slot2={newgid,clone,0}, cnt 2->3
 *  - constructor-time insertion precedes menu-init structure building (cache problem moot)
 */
typedef long s64;
typedef unsigned long u64;
typedef unsigned int u32;
typedef unsigned char u8;

#define SYS_openat 56
#define SYS_close  57
#define SYS_read   63
#define SYS_write  64
#define AT_FDCWD (-100)
#define O_RDONLY 0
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

static s64 ustrlen(const char *s) { s64 n = 0; while (s[n]) n++; return n; }

static s64 logfd = -1;
static void lg(const char *m) {
    if (logfd < 0) return;
    svc4(SYS_write, logfd, (s64)m, ustrlen(m), 0);
}
static void lghex(u64 v) {
    char b[19]; b[0] = '0'; b[1] = 'x';
    for (int i = 0; i < 16; i++) {
        int n = (v >> ((15 - i) * 4)) & 0xf;
        b[2 + i] = n < 10 ? '0' + n : 'a' + n - 10;
    }
    b[18] = '\n';
    if (logfd >= 0) svc4(SYS_write, logfd, (s64)b, 19, 0);
}

volatile unsigned int pilot_fx30_v1_marker = 0x46583330;

/* appFw.so RW segment layout (6.01): vaddr 0x3d23d38 = file 0x3d13d38.
 * target group hdr static vaddr: file 0x3d1bcc0 + 0x10000 = 0x3d2bcc0 */
#define RW_SEG_VADDR   0x3d23d38UL
#define GROUP_HDR_VA   0x3d2bcc0UL
#define DESC_SIZE      0x98
#define NEWGID         0x1cf   /* hole gid near existing range; verify against array later */

/* find appFw.so rw mapping start in /proc/self/maps */
static u64 find_rw_base(char *buf, s64 n) {
    /* lines: start-end perm ... path ; want the rw-p mapping of appFw.so */
    u64 rwstart = 0;
    s64 i = 0;
    while (i < n) {
        /* parse hex start */
        u64 start = 0;
        while (i < n && buf[i] != '-') {
            char c = buf[i++];
            if (c >= '0' && c <= '9') start = (start << 4) | (c - '0');
            else if (c >= 'a' && c <= 'f') start = (start << 4) | (c - 'a' + 10);
        }
        /* scan to end of line capturing perms+path */
        int rw = 0, appfw = 0;
        s64 ls = i;
        while (i < n && buf[i] != '\n') {
            if (buf[i] == 'r' && buf[i+1] == 'w' && buf[i+2] == '-' && buf[i+3] == 'p') rw = 1;
            if (buf[i] == 'a' && buf[i+1] == 'p' && buf[i+2] == 'p' && buf[i+3] == 'F') appfw = 1;
            i++;
        }
        (void)ls;
        if (rw && appfw) { rwstart = start; break; }
        i++;
    }
    return rwstart;
}

__attribute__((constructor)) static void pilot_init(void) {
    logfd = svc4(SYS_openat, AT_FDCWD, (s64)"/tmp/wildmenu-insert.log", O_WRONLY | O_CREAT | O_TRUNC, 0644);
    lg("wildmenu payload constructor\n");

    static char buf[8192];
    s64 mfd = svc4(SYS_openat, AT_FDCWD, (s64)"/proc/self/maps", O_RDONLY, 0);
    if (mfd < 0) { lg("E: maps open\n"); return; }
    s64 n = svc4(SYS_read, mfd, (s64)buf, sizeof(buf) - 1, 0);
    svc4(SYS_close, mfd, 0, 0, 0);
    if (n <= 0) { lg("E: maps read\n"); return; }
    buf[n] = 0;

    u64 rwbase = find_rw_base(buf, n);
    lg("rwbase: "); lghex(rwbase);
    if (!rwbase) { lg("E: no rw mapping (appFw maybe not loaded yet)\n"); return; }

    u64 hdr = rwbase + (GROUP_HDR_VA - RW_SEG_VADDR);
    volatile u32 *phdr = (volatile u32 *)hdr;
    u32 type = phdr[0], cnt = phdr[2];
    lg("hdr type/cnt: "); lghex(type); lghex(cnt);
    if (type != 4 || cnt != 2) { lg("E: hdr mismatch - layout differs\n"); return; }

    volatile u64 *slots = (volatile u64 *)(hdr + 16);
    u64 gid0 = slots[0], sd0 = slots[1];
    lg("slot0 gid/sdesc: "); lghex(gid0); lghex(sd0);
    if (gid0 != 0xd0 || sd0 < 0x100000) { lg("E: slot0 mismatch\n"); return; }
    if (slots[6] /* slot2.gid */ != 0) { lg("E: slot2 occupied\n"); return; }

    /* clone desc into spare slots 10-16 (zero/unused; firmware reads only cnt slots).
     * slot10 at hdr+16+10*24; 0x98 bytes spans into slot16 - all spare, safe. */
    u8 *clone = (u8 *)(hdr + 16 + 10 * 24);
    volatile u8 *src = (volatile u8 *)sd0;
    for (int i = 0; i < DESC_SIZE; i++) clone[i] = src[i];
    lg("clone at: "); lghex((u64)clone);

    slots[6] = NEWGID;
    slots[7] = (u64)clone;
    slots[8] = 0;
    phdr[2] = 3;
    lg("inserted gid: "); lghex(NEWGID);
    lg("count now: "); lghex(phdr[2]);
    lg("DONE\n");
}
