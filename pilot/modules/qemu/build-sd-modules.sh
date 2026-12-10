#!/usr/bin/env bash
# Build QEMU-only FX30 Pilot artifacts using the local upstream source checkout.
set -euo pipefail

if [[ $# != 2 || ! -d $1/lib || ! -d $2 ]]; then
    echo "Usage: bash $0 <FX30 guest sysroot> <existing output directory>" >&2
    exit 2
fi

source_dir=$(cd "$(dirname "$0")/../../upstream" && pwd)
sysroot=$(cd "$1" && pwd)
output=$(cd "$2" && pwd)
cc=${PILOT_CC:-aarch64-linux-gnu-gcc}
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT

# Keep target-specific QEMU changes out of the upstream checkout.
python3 - "$source_dir" "$build" <<'PY'
from pathlib import Path
import sys

source, build = map(Path, sys.argv[1:])
paths = [source / "models.json", source / "tools/pilot_tool/models.py",
         source / "modules/pilot_canvas/localization.h"]
for directory in ("patch", "modules/menu_ui", "modules/menu_ui/targets"):
    paths.extend(p for p in (source / directory).iterdir()
                 if p.suffix in (".c", ".h", ".inc", ".sh"))
for path in paths:
    dest = build / path.relative_to(source)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")

def replace(path, old, new):
    text = path.read_text()
    if text.count(old) != 1:
        raise SystemExit(f"Upstream build changed: expected one match in {path.name}: {old}")
    path.write_text(text.replace(old, new))

# The QEMU FAT backend reads short names only. Do not change the device build.
replace(build / "patch/pilot_modules.c", "%c:/pilot/modules.json", "%c:/pilot/modules.jsn")
# menu_ui independently reads the same manifest. Without the same QEMU-only
# short-name adaptation it falls back to a synthetic one-entry list. Patch only
# the read path: menu_ui writes an object map when toggling modules, while the
# loader currently accepts only the array form. Retargeting that write onto
# modules.jsn would corrupt the boot manifest for the next boot; leaving it on
# the long name keeps it inert in QEMU (at worst a shadow modules.json).
menu_ui = build / "modules/menu_ui/pilot_menu_ui.c"
menu_ui_text = menu_ui.read_text(encoding="utf-8")
read_impl = '''static int read_modules_json_fsys(char *buf, size_t cap)
{
    char path[64];
    ensure_pilot_drive_letter();
    snprintf(path, sizeof(path), "%c:/pilot/modules.json", g_pilot_drive_letter);
    return read_pilot_file_fsys(path, buf, cap);
}
'''
if menu_ui_text.count(read_impl) != 1:
    raise SystemExit("Upstream menu_ui changed: read_modules_json_fsys no longer matches")
menu_ui_text = menu_ui_text.replace(
    read_impl, read_impl.replace("modules.json", "modules.jsn"))
# The QEMU card uses the 8.3 module name menuui.so. Upstream registers menu_ui's
# options under its long device filename; keep the registry name aligned with
# the QEMU manifest or the 4daac1e merge logic adds a duplicate module row.
reg_long = '(void)register_options_locked("pilot_menu_ui.so", g_menu_ui_options, 1u);'
if menu_ui_text.count(reg_long) != 1:
    raise SystemExit("Upstream menu_ui changed: menu_ui option registration no longer matches")
menu_ui_text = menu_ui_text.replace(
    reg_long, '(void)register_options_locked("menuui.so", g_menu_ui_options, 1u);')
menu_ui.write_text(menu_ui_text, encoding="utf-8")
script = build / "patch/build_pilot_dso.sh"
entry = next(line for line in script.read_text().splitlines(keepends=True) if "/patch/pilot_entry.c" in line)
replace(script, entry, entry + entry.replace("pilot_entry", "qemu_glibc_compat"))
link = '-Wl,-soname,"$pilot_soname"'
replace(script, link, link + " -Wl,-z,max-page-size=0x1000")
PY

# GCC's newer glibc headers can redirect these calls to symbols absent on FX30.
cat > "$build/patch/qemu_glibc_compat.c" <<'C'
#include <stdarg.h>

extern int pilot_vsscanf(const char *, const char *, va_list) __asm__("vsscanf");
extern unsigned long long pilot_strtoull(const char *, char **, int) __asm__("strtoull");

int __isoc23_sscanf(const char *text, const char *fmt, ...)
{
    va_list args;
    va_start(args, fmt);
    int result = pilot_vsscanf(text, fmt, args);
    va_end(args);
    return result;
}

unsigned long long __isoc23_strtoull(const char *text, char **end, int base)
{
    return pilot_strtoull(text, end, base);
}
C

PILOT_MODEL=fx30 PILOT_CC="$cc" PILOT_SYSROOT="$sysroot" \
    PILOT_OUT="$output/pilot_fx30.so" bash "$build/patch/build_pilot_dso.sh"
PILOT_MODEL=fx30 AARCH64_CC="$cc" PILOT_A6700_SYSROOT="$sysroot" \
    bash "$build/modules/menu_ui/build.sh" "$output/pilot_menu_ui_fx30.so"
