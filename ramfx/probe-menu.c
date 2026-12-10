/* QEMU-only layout probe. It does not publish an entry or modify camera RAM. */
#define _GNU_SOURCE
#include <errno.h>
#include <link.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static int mapped(const struct dl_phdr_info *info, uintptr_t offset, size_t length)
{
    for (size_t i = 0; i < info->dlpi_phnum; ++i) {
        const ElfW(Phdr) *ph = &info->dlpi_phdr[i];
        if (ph->p_type == PT_LOAD && (ph->p_flags & PF_R) &&
            offset >= ph->p_vaddr && length <= ph->p_memsz &&
            offset - ph->p_vaddr <= ph->p_memsz - length)
            return 1;
    }
    return 0;
}

static int matches(const struct dl_phdr_info *info, uintptr_t offset,
                   const void *bytes, size_t length)
{
    return mapped(info, offset, length) &&
           memcmp((const void *)(info->dlpi_addr + offset), bytes, length) == 0;
}

static int pointer_matches(const struct dl_phdr_info *info, uintptr_t offset, uintptr_t target)
{
    uintptr_t expected = info->dlpi_addr + target;
    return matches(info, offset, &expected, sizeof(expected));
}

static int inspect(struct dl_phdr_info *info, size_t size, void *unused)
{
    (void)size;
    (void)unused;
    const char *name = strrchr(info->dlpi_name, '/');
    if (strcmp(name ? name + 1 : info->dlpi_name, "appFw.so") != 0)
        return 0;

    static const uint32_t lookup[] = {0xf941d800, 0xf861d800};
    static const uint32_t group[] = {0x2f, 0x020061c4, 12, 0};
    static const uintptr_t empty_row[3] = {0};
    static const uintptr_t empty_gid = 0;
    int ok =
        matches(info, 0x1dbced4, lookup, sizeof(lookup)) &&
        matches(info, 0x3d340d0, group, sizeof(group)) &&
        matches(info, 0x3d34200, empty_row, sizeof(empty_row)) &&
        pointer_matches(info, 0x4759ad0, 0x3d27e88) &&
        pointer_matches(info, 0x46fa2e8, 0x3d37850) &&
        pointer_matches(info, 0x47543b0, 0x48123d0) &&
        pointer_matches(info, 0x48137a0, 0x43c1ef0) &&
        matches(info, 0x48123d0 + 0x4b7 * 8, &empty_gid, sizeof(empty_gid)) &&
        pointer_matches(info, 0x471bae8, 0x78a7ee0) &&
        pointer_matches(info, 0x3d45138, 0x212f288) &&
        pointer_matches(info, 0x3d45140, 0x20067e4) &&
        pointer_matches(info, 0x3d40a10, 0x216c2bc) &&
        pointer_matches(info, 0x3d40a18, 0x1f85c88);
    fprintf(stderr, "FX30_RAMFX_LAYOUT %s base=%p gid=0x4b7 list=0x277 detail=0x1a8 writes=0\n",
            ok ? "MATCH" : "MISMATCH", (void *)info->dlpi_addr);
    return 1;
}

static void *probe_worker(void *unused)
{
    (void)unused;
    for (unsigned i = 0; i < 600; ++i) {
        if (dl_iterate_phdr(inspect, NULL) != 0)
            return NULL;
        usleep(100000);
    }
    fprintf(stderr, "FX30_RAMFX_LAYOUT APPFW_NOT_FOUND writes=0\n");
    return NULL;
}

__attribute__((constructor)) static void probe_init(void)
{
    if (!program_invocation_short_name || strcmp(program_invocation_short_name, "im.elf") != 0)
        return;
    pthread_t thread;
    if (pthread_create(&thread, NULL, probe_worker, NULL) == 0)
        pthread_detach(thread);
}
