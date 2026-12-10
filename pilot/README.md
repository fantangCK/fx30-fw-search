# FX30 Pilot

- [SD card and offline tools](sd.md): host CLI, SD module management and firmware checks.
- [Submenu investigation](qemu-submenu-investigation.md): current QEMU status and reproduction evidence.
- [QEMU adapter](qemu/): launcher, upstream patch map copy and archived payload. The shared [QEMU kit installer](../qemu/kit/install.sh) still installs the Pilot launcher.
- [Binary archive](binaries/README.md): release originals, QEMU variants and unverified device candidates.
- [QEMU evidence](evidence/): frames, run notes and static analysis.
- `upstream/`: upstream Pilot submodule, pinned at `495970b`. Initialize it with `git submodule update --init --recursive pilot/upstream`.
- `local/`: ignored device state, SD backups and logs.

Run `python tools/fx30_tool.py pilot doctor` from the repository root to check
the local setup. The interactive `python fx30.py` entry point is unchanged.
