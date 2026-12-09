#!/usr/bin/env python3
"""Interactive FX30 menu navigator, queue-based.

Key producers (keypad.py etc.) drop numbered files into /tmp/navq/.
Driver consumes them in order, one key at a time, screendump after each.
Commands: MENU ENTER UP DOWN LEFT RIGHT FN SHUTTER SHUTTER_HALF EXPOSURE_MODE
Special: DUMP, QUIT, SEQ:A,B,C
"""
import sys
import time
from pathlib import Path

KIT = Path('/root/fx30/fx30-qemu/runtime/analysis')
sys.path.insert(0, str(KIT))
from fx30_qemu import Guest

CMDS = {'MENU': '1ab', 'FN': '7095', 'ENTER': '1ac', 'UP': '3', 'DOWN': '30',
        'LEFT': '15', 'RIGHT': '1af', 'EXPOSURE_MODE': '71c7', 'SHUTTER': 'a7',
        'SHUTTER_HALF': '1f1', 'DELETE': '1f1'}

EXTRA = ('fx30.run=1 memrsv=0x00020000@0x41d000000:uc fullsystem.sound-owner=1 '
         'memrsv=0x00500000@0x41e100000:uc memrsv=0x00160000@0x41c000000:uc '
         'fullsystem.pin-control-memory=1 memrsv=0x00002000@0x500000000:uc')

QDIR = Path('/tmp/navq')


def main():
    run = Path(sys.argv[1])
    settle = 150
    if '--seconds' in sys.argv:
        settle = int(sys.argv[sys.argv.index('--seconds') + 1])
    run.mkdir(parents=True, exist_ok=True)
    QDIR.mkdir(exist_ok=True)
    for old in QDIR.iterdir():
        old.unlink()
    frame = [0]

    def dump(vm, tag=''):
        n = frame[0]
        frame[0] += 1
        ppm = run / ('frame-%03d%s.ppm' % (n, ('-' + tag) if tag else ''))
        vm.screendump(ppm)
        print('DUMPED', ppm, flush=True)

    def press(vm, key, code=None):
        code = code or CMDS[key]
        for status in (1, 0):
            command = ("echo '%s %d' > /tmp/fx30-key.request.new; "
                       "mv /tmp/fx30-key.request.new /tmp/fx30-key.request; "
                       "sleep 0.8; tries=0; "
                       "while test -e /tmp/fx30-key.request && test $tries -lt 50; do "
                       "sleep 0.1; tries=$((tries + 1)); done; "
                       "test ! -e /tmp/fx30-key.request" % (code, status))
            try:
                out, rc = vm.run(command, timeout=45)
            except Exception as exc:
                print('KEY', key, status, 'TIMEOUT', exc, flush=True)
                return False
            print('KEY', key, status, 'rc', rc, flush=True)
            if rc:
                return False
        return True

    def handle(vm, text):
        rawtext = text.strip()
        text = rawtext.upper()
        if not text:
            return True
        if text == 'QUIT':
            return False
        if text == 'DUMP':
            dump(vm)
        elif text in CMDS:
            ok = press(vm, text)
            time.sleep(2)
            dump(vm, text.lower())
            if not ok:
                print('PRESS_FAILED', text, flush=True)
        elif text.startswith('RAW:'):
            hexcode = text[4:].strip().lower()
            try:
                int(hexcode, 16)
            except ValueError:
                print('BAD_RAW_CODE', hexcode, flush=True)
                return True
            ok = press(vm, 'RAW:' + hexcode, code=hexcode)
            time.sleep(2)
            dump(vm, 'raw' + hexcode)
            if not ok:
                print('PRESS_FAILED', hexcode, flush=True)
        elif text.startswith('SEQ:'):
            for key in text[4:].split(','):
                key = key.strip()
                if key in CMDS:
                    press(vm, key)
                    time.sleep(2)
                    dump(vm, key.lower())
        elif text == 'PROBE':
            cmd = ('P=$(pidof im.elf); echo "== product_column (7=FX30):"; '
                   '/simulation/menu-readmem /proc/$P/mem 0x47d20b0 4 appFw.so 2>&1; '
                   'echo "== mode/drive evidence:"; '
                   'grep -aE "MODE_PROBE|DRIVE|still|general|exposure" /tmp/im.log 2>/dev/null | tail -8; '
                   'echo "== key thread states:"; '
                   'for t in /proc/$P/task/*; do read N < $t/comm; read W < $t/wchan; echo "$N $W"; done 2>/dev/null | grep -aE "AppFw|IMD|Seq" | head -8')
            try:
                out, rc = vm.run(cmd, timeout=45)
                Path('/root/probe.txt').write_bytes(out if isinstance(out, bytes) else str(out).encode())
                print('PROBE rc', rc, '-> /root/probe.txt', flush=True)
            except Exception as exc:
                print('PROBE_TIMEOUT', exc, flush=True)
        elif rawtext.startswith('SHX:'):
            try:
                cmd = bytes.fromhex(rawtext[4:].strip()).decode()
            except Exception as exc:
                print('SHX_BAD_HEX', exc, flush=True)
                return True
            print('SHX_EXEC len', len(cmd), flush=True)
            try:
                out, rc = vm.run(cmd, timeout=300)
                n = len(list(Path('/root').glob('sh-out-*.txt')))
                data = out if isinstance(out, bytes) else str(out).encode()
                (Path('/root') / ('sh-out-%02d.txt' % n)).write_bytes(data)
                Path('/root/sh-out.txt').write_bytes(data)
                print('SHX_DONE rc', rc, flush=True)
            except Exception as exc:
                print('SHX_TIMEOUT', exc, flush=True)
        else:
            print('UNKNOWN_CMD', text, flush=True)
        return True

    with Guest(run, KIT / 'ui.cpio', smp=1, display='gtk,gl=off', extra_cmdline=EXTRA) as vm:
        vm.wait_ready(240)
        print('READY, settling %ds' % settle, flush=True)
        time.sleep(settle)
        dump(vm, 'initial')
        bootseq = Path('/root/bootseq.txt')
        if bootseq.exists():
            keys = [k.strip().upper() for k in bootseq.read_text().replace('\n', ',').split(',') if k.strip()]
            print('BOOTSEQ replay:', keys, flush=True)
            for key in keys:
                if key in CMDS:
                    press(vm, key)
                    time.sleep(2)
                    dump(vm, 'boot-' + key.lower())
            print('BOOTSEQ done', flush=True)
        print('NAVLOOP_START', flush=True)
        while True:
            jobs = sorted(QDIR.iterdir()) if QDIR.exists() else []
            for job in jobs:
                try:
                    text = job.read_text()
                except Exception:
                    text = ''
                try:
                    job.unlink()
                except Exception:
                    pass
                if not handle(vm, text):
                    print('NAVLOOP_END quit', flush=True)
                    return
            time.sleep(0.4)


if __name__ == '__main__':
    main()
