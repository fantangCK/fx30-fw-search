"""Run inside gdb-multiarch to trace one FX30 slab page descriptor."""
import json
import os
import struct
import time
from pathlib import Path

import gdb


BUG_PC = 0xffffff80081838b8
BUG_CODE = bytes.fromhex('000021d4')
DEFAULT_PAGE = 0xffffffbf017a0578
MAX_EVENTS = 2048


def trace():
    run = Path(os.environ['FX30_SLAB_RUN'])
    page = int(os.environ.get('FX30_SLAB_PAGE', hex(DEFAULT_PAGE)), 0)
    if page < 0xffff000000000000 or page % 8:
        raise gdb.GdbError('Expected an aligned guest kernel page descriptor address')
    socket = (run / 'gdb-socket.txt').read_text().strip()
    gdb.execute('set architecture aarch64')
    gdb.execute('target remote ' + socket)
    inferior = gdb.selected_inferior()
    watchpoints = []
    started = time.monotonic()

    def read(address, size):
        return bytes(inferior.read_memory(address, size))

    def state():
        raw = read(page, 0x38)
        return {
            'active': struct.unpack_from('<I', raw, 0x18)[0],
            'next': hex(struct.unpack_from('<Q', raw, 0x20)[0]),
            'prev': hex(struct.unpack_from('<Q', raw, 0x28)[0]),
            'cache': hex(struct.unpack_from('<Q', raw, 0x30)[0]),
        }

    def reg(name):
        return int(gdb.parse_and_eval('$' + name)) & ((1 << 64) - 1)

    try:
        if read(BUG_PC, 4) != BUG_CODE:
            raise gdb.GdbError('Kernel instruction does not match the verified FX30 image')
        with (run / ('slab-watch-%x.jsonl' % page)).open('x', buffering=1) as log:
            def emit(event, **fields):
                log.write(json.dumps(dict(event=event, seconds=round(time.monotonic() - started, 6),
                                          **fields)) + '\n')

            previous = state()
            changes = 0
            emit('armed', page=hex(page), state=previous)

            class FieldWatch(gdb.Breakpoint):
                def __init__(self, name, offset, ctype):
                    super().__init__('*(%s *)%#x' % (ctype, page + offset),
                                     gdb.BP_WATCHPOINT, wp_class=gdb.WP_WRITE, internal=True)
                    self.field = name

                def stop(self):
                    nonlocal previous, changes
                    current = state()
                    if current == previous:
                        return False
                    emit('change', field=self.field, pc=hex(reg('pc')), lr=hex(reg('x30')),
                         before=previous, after=current)
                    previous = current
                    changes += 1
                    return changes >= MAX_EVENTS

            fields = [('active', 0x18, 'unsigned int'), ('next', 0x20, 'unsigned long long'),
                      ('prev', 0x28, 'unsigned long long'), ('cache', 0x30, 'unsigned long long')]
            for field in fields:
                watchpoints.append(FieldWatch(*field))
            if any(bp.type != gdb.BP_HARDWARE_WATCHPOINT for bp in watchpoints):
                raise gdb.GdbError('Hardware watchpoints required; refusing a single-step fallback')
            watchpoints.append(gdb.Breakpoint('*%#x' % BUG_PC, gdb.BP_HARDWARE_BREAKPOINT,
                                               internal=True))
            print('Watching FX30 slab page %#x; Ctrl-C detaches and resumes the VM.' % page)
            gdb.execute('continue')
            if reg('pc') == BUG_PC:
                actual_page = reg('x0')
                emit('slab-bug', matched=(actual_page == page), page=hex(actual_page),
                     cache=hex(reg('x27')), active=reg('x2') & 0xffffffff,
                     capacity=reg('x1') & 0xffffffff, changes=changes)
                print('SLAB assertion: page=%#x matched=%s changes=%d' %
                      (actual_page, actual_page == page, changes))
            else:
                emit('stopped', pc=hex(reg('pc')), changes=changes, limit=(changes >= MAX_EVENTS))
    finally:
        for bp in watchpoints:
            if bp.is_valid():
                bp.delete()
        if inferior.is_valid() and inferior.pid:
            gdb.execute('detach')


trace()
