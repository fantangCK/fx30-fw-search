#!/usr/bin/env python3
"""FX30 adaptation wrapper for the upstream Pilot AP flash controller.

Upstream patch/on_camera.py is model-agnostic for the AP patch windows, but its
host-side persistent bootstrap path is still hardcoded to /usr/lib/pilot.so.
The FX30 AP hook instead loads /usr/lib/pilot_fx30.so.  Importing the upstream
module and overriding its runtime constants keeps this repository small and
lets us track upstream fixes without vendoring a 1400-line copy.
"""

from __future__ import annotations

import sys
from pathlib import Path

PATCH_DIR = Path(__file__).resolve().parent / "upstream" / "patch"

if not (PATCH_DIR / "on_camera.py").is_file():
    raise SystemExit(
        "ERROR: pilot/upstream is missing. Run: "
        "git submodule update --init --recursive pilot/upstream"
    )

sys.path.insert(0, str(PATCH_DIR))

import on_camera  # noqa: E402

# Camera-side persistent bootstrap used by the FX30 patch island.
on_camera.PILOT_DEVICE_PATH = "/tmp/jiritsu/../../usr/lib/pilot_fx30.so"

# The WBI backup file is intentionally left at the upstream generic path:
# /usr/lib/pilot_wbi_hdr.bak.  It is a backup container, not the bootstrap DSO,
# and the FX30 writer artifact uses that same generic path.


if __name__ == "__main__":
    try:
        raise SystemExit(on_camera.main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(4)
