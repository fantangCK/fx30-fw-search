#!/usr/bin/env python3
"""Control the isolated FX30 Wildcard QEMU session from a second terminal."""

import argparse
from pathlib import Path
import tempfile
import time
import uuid

QUEUE = Path("/tmp/navq")
CHOICES = {"1": "status", "2": "raw-on", "3": "raw-off"}


def request(run, action):
    token = uuid.uuid4().hex
    reply = run / f"wildcard-{token}.txt"
    job = QUEUE / f"{time.time_ns():020d}-{token}"
    with tempfile.TemporaryDirectory(prefix="fx30-wildcard-", dir=QUEUE.parent) as directory:
        staged = Path(directory) / job.name
        staged.write_text(f"WILDCARD:{run.name}:{token}:{action}\n", encoding="ascii")
        staged.rename(job)
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        if reply.is_file():
            return reply.read_text(encoding="utf-8")
        time.sleep(0.2)
    job.unlink(missing_ok=True)
    raise TimeoutError("No navigator reply; do not assume the RAM change succeeded.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="RAMFX run directory printed by start.sh")
    args = parser.parse_args()
    log = args.run / "navdriver.log"
    if not args.run.name.startswith("ramfx-") or not log.is_file() or not QUEUE.is_dir():
        parser.exit(1, "No Wildcard navigator; launch ramfx/start.sh first.\n")
    with log.open("rb") as stream:
        if not any(b"NAVLOOP_START" in line for line in stream):
            parser.exit(1, "Wait for NAVLOOP_START in navdriver.log.\n")
    while True:
        print("\nFX30 Wildcard | 1 Status  2 RAW unlock  3 RAW stock  0 Exit")
        try:
            choice = input("> ").strip()
        except (KeyboardInterrupt, EOFError):
            return
        if choice == "0":
            return
        if choice in CHOICES:
            try:
                print(request(args.run, CHOICES[choice]), end="")
            except OSError as exc:
                print(exc)


if __name__ == "__main__":
    main()
