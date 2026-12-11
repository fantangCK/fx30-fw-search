"""GDB-side bounded SLAB transition trace for the FX30 6.01 kernel.

In addition to the allocator transition breakpoints, pages that enter a target
cache's full list are dynamically considered for a bounded set of write
watchpoints on page->active.  The watchpoint set is deliberately small because
the emulated AArch64 target has only a small hardware watchpoint budget.
"""
import json
import os
import struct
import time
from collections import deque
from pathlib import Path

import gdb


BUG = 0xffffff80081838b8
NAMES = {0xffffff80085b8168: 'proc_inode_cache', 0xffffff80085c0178: 'radix_tree_node'}
# Migration PCs follow the list writes. The two extra free probes bracket the count and freelist writes.
SITES = {
    0xffffff800818358c: (0x7100033f, 'refill', 'x27', 'x0', 'x28'),
    0xffffff8008183880: (0xa9438682, 'grow', 'x27', 'x19', 'x20'),
    0xffffff8008182b60: (0x54fffb2c, 'free-partial', 'x0', 'x3', 'x8'),
    0xffffff8008182ac0: (0x5400052d, 'free-empty', 'x0', 'x3', 'x8'),
    0xffffff8008182b1c: (0xb9001867, 'free-before-count', 'x0', 'x3', 'x8'),
    0xffffff8008182b40: (0xb9401865, 'free-after-slot', 'x0', 'x3', 'x8'),
}
HISTORY = 2048
HARD_WATCHPOINT_LIMIT = 4
WRITE_EVENT_LIMIT = 512
ALLOC_START = 0xffffff8008183418
ALLOC_END = 0xffffff8008183a6c
FREE_START = 0xffffff8008182a58
FREE_END = 0xffffff8008182be0
PAGE_ATOMIC_INC_START = 0xffffff800816f268
PAGE_ATOMIC_INC_END = 0xffffff800816f28c
PAGE_INSERT_START = 0xffffff8008165858
PAGE_INSERT_END = 0xffffff8008165abc


def env_int(name, default, minimum, maximum):
    try:
        value = int(os.environ.get(name, str(default)), 0)
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def trace():
    run = Path(os.environ['FX30_SLAB_RUN'])
    socket = (run / 'gdb-socket.txt').read_text().strip()
    gdb.execute('set architecture aarch64')
    gdb.execute('target remote ' + socket)
    inferior = gdb.selected_inferior()
    points = []
    histories = {name: deque(maxlen=HISTORY) for name in NAMES.values()}
    counts = dict.fromkeys(histories, 0)
    started = time.monotonic()
    failure = None
    stop_result = None
    full_watch_limit = env_int('FX30_SLAB_FULL_WATCHES', HARD_WATCHPOINT_LIMIT,
                               0, HARD_WATCHPOINT_LIMIT)
    write_event_limit = env_int('FX30_SLAB_WATCH_WRITE_EVENTS', WRITE_EVENT_LIMIT,
                                1, 100000)
    priority_pages = set()
    for token in os.environ.get('FX30_SLAB_PRIORITY_PAGES', '').replace(',', ' ').split():
        try:
            priority_pages.add(int(token, 0))
        except ValueError:
            pass
    watched = {}
    watch_bps = {}
    watch_records = []
    watch_stats = dict(armed=0, skipped=0, evicted=0, disarmed=0, insert_errors=0)
    full_pages = {}
    total_write_hits = 0

    def read(addr, size):
        return bytes(inferior.read_memory(addr, size))

    def reg(name):
        return int(gdb.parse_and_eval('$' + name)) & ((1 << 64) - 1)

    def cache_info(cache):
        raw = read(cache + 0x24, 0x3c)
        return NAMES.get(struct.unpack_from('<Q', raw, 0x34)[0]), struct.unpack_from('<I', raw)[0]

    def page_info(page):
        active, next_link, prev_link, owner = struct.unpack('<I4xQQQ', read(page + 0x18, 32))
        return dict(page=hex(page), active=active, next=hex(next_link), prev=hex(prev_link),
                    owner=hex(owner))

    def register_snapshot():
        rows = {}
        for number in range(31):
            name = 'x%d' % number
            rows[name] = hex(reg(name))
        rows['sp'] = hex(reg('sp'))
        return rows

    def pc_class(pc):
        # Watchpoint PCs can be the instruction following the write, hence the small slack.
        if FREE_START <= pc <= FREE_END + 4:
            return 'free_block'
        if ALLOC_START <= pc <= ALLOC_END + 4:
            return 'cache_alloc'
        if PAGE_ATOMIC_INC_START <= pc <= PAGE_ATOMIC_INC_END + 4:
            return 'page-atomic-inc'
        if PAGE_INSERT_START <= pc <= PAGE_INSERT_END + 4:
            return 'page-insert'
        return 'other'

    def seconds():
        return round(time.monotonic() - started, 6)

    def public_write(row):
        return {key: value for key, value in row.items()
                if key not in ('registers', 'instruction_window')}

    with (run / 'slab-cache-trace.json').open('x') as log, \
            (run / 'slab-full-watch.jsonl').open('x', buffering=1) as watch_log:
        result = {}

        def emit(event, **fields):
            row = dict(event=event, seconds=seconds(), **fields)
            watch_log.write(json.dumps(row, sort_keys=True) + '\n')

        def disarm_watch(page, reason, seq=None):
            rec = watched.pop(page, None)
            bp = watch_bps.pop(page, None)
            if rec is None:
                return False
            rec['disarmed'] = dict(reason=reason, seconds=seconds(), seq=seq)
            watch_stats['disarmed'] += 1
            emit('watch-disarmed', page=hex(page), cache=rec['cache'], reason=reason, seq=seq)
            if bp is not None and bp.is_valid():
                bp.delete()
            return True

        class ActiveWatch(gdb.Breakpoint):
            def __init__(self, page):
                super().__init__('*(unsigned int *)%#x' % (page + 0x18),
                                 gdb.BP_WATCHPOINT, wp_class=gdb.WP_WRITE, internal=True)
                self.page = page

            def stop(self):
                nonlocal failure, stop_result, total_write_hits
                try:
                    rec = watched.get(self.page)
                    pc, lr = reg('pc'), reg('x30')
                    if rec is None:
                        emit('watch-stale-hit', page=hex(self.page), pc=hex(pc), lr=hex(lr))
                        return False
                    before = rec['last_active']
                    snapshot = page_info(self.page)
                    after = snapshot['active']
                    where = pc_class(pc)
                    expected_free = (bool(rec.get('leaving')) and where == 'free_block' and
                                     after + 1 == before)
                    total_write_hits += 1
                    rec['write_hits'] += 1
                    row = dict(page=hex(self.page), cache=rec['cache'], before=before, after=after,
                               capacity=rec['capacity'], pc=hex(pc), lr=hex(lr), pc_class=where,
                               expected_free=expected_free, snapshot=snapshot,
                               hit=total_write_hits)
                    if not expected_free:
                        row['registers'] = register_snapshot()
                        try:
                            row['instruction_window'] = read(pc - 16, 32).hex()
                        except gdb.error:
                            pass
                        try:
                            row['x24_qwords'] = [hex(value) for value in struct.unpack('<QQ', read(reg('x24') - 8, 16))]
                        except gdb.error:
                            pass
                        frames = []
                        fp = reg('x29')
                        for _ in range(8):
                            try:
                                prev_fp, frame_lr = struct.unpack('<QQ', read(fp, 16))
                            except gdb.error:
                                break
                            frames.append(dict(fp=hex(fp), lr=hex(frame_lr)))
                            if prev_fp <= fp or prev_fp - fp > 0x10000:
                                break
                            fp = prev_fp
                        row['frame_chain'] = frames
                    if len(rec['writes']) < 128:
                        rec['writes'].append(public_write(row))
                    rec['last_active'] = after
                    emit('active-write', **row)
                    if total_write_hits >= write_event_limit:
                        stop_result = dict(event='watch-write-limit', limit=write_event_limit,
                                           page=hex(self.page), cache=rec['cache'], write=row,
                                           watch=rec)
                        return True
                    if expected_free or after == before:
                        return False
                    stop_result = dict(event='cpu-active-write-while-full', cache=rec['cache'],
                                       page=hex(self.page), before=before, after=after,
                                       capacity=rec['capacity'], pc=hex(pc), lr=hex(lr),
                                       pc_class=where, snapshot=snapshot, write=row, watch=rec)
                    return True
                except gdb.error as exc:
                    failure = str(exc)
                    return True

        def arm_watch(page, cache, cache_name, capacity, node, kind, seq, active):
            if page in watched:
                return True
            if len(watched) >= full_watch_limit:
                evict = None
                evict_reason = None
                if page in priority_pages:
                    candidates = [candidate for candidate, rec in watched.items()
                                  if candidate not in priority_pages and not rec.get('leaving')]
                    if candidates:
                        grow_pages = [candidate for candidate in candidates
                                      if watched[candidate]['enter_kind'] == 'grow']
                        choices = grow_pages or candidates
                        evict = min(choices, key=lambda candidate: watched[candidate]['armed_seconds'])
                        evict_reason = 'priority-page'
                elif kind == 'refill':
                    grow_pages = [candidate for candidate, rec in watched.items()
                                  if rec['enter_kind'] == 'grow' and candidate not in priority_pages
                                  and not rec.get('leaving')]
                    if grow_pages:
                        evict = min(grow_pages, key=lambda candidate: watched[candidate]['armed_seconds'])
                        evict_reason = 'refill-priority'
                if evict is None:
                    watch_stats['skipped'] += 1
                    emit('watch-skipped', page=hex(page), cache=cache_name, enter_kind=kind,
                         enter_seq=seq, reason='watchpoint-quota', limit=full_watch_limit,
                         priority=(page in priority_pages))
                    return False
                old = watched[evict]
                watch_stats['evicted'] += 1
                emit('watch-evicted', page=hex(evict), cache=old['cache'], reason=evict_reason,
                     replacement=hex(page), replacement_seq=seq)
                disarm_watch(evict, evict_reason, seq)
            try:
                bp = ActiveWatch(page)
            except gdb.error as exc:
                watch_stats['insert_errors'] += 1
                emit('watch-insert-error', page=hex(page), cache=cache_name, error=str(exc),
                     enter_kind=kind, enter_seq=seq)
                return False
            rec = dict(page=hex(page), cache=cache_name, cache_addr=hex(cache), capacity=capacity,
                       node=hex(node), enter_kind=kind, enter_seq=seq, armed_seconds=seconds(),
                       priority=(page in priority_pages), active_at_arm=active, last_active=active,
                       writes=[], write_hits=0, leaving=False)
            watch_records.append(rec)
            watched[page] = rec
            watch_bps[page] = bp
            watch_stats['armed'] += 1
            emit('watch-armed', page=hex(page), cache=cache_name, enter_kind=kind,
                 enter_seq=seq, active=active, capacity=capacity, watched=len(watched),
                 limit=full_watch_limit)
            return True

        def watch_evidence(page):
            key = hex(page)
            rec = watched.get(page)
            if rec is not None:
                return dict(state='watched', record=rec)
            for candidate in reversed(watch_records):
                if candidate['page'] == key:
                    return dict(state='previously-watched', record=candidate)
            return dict(state='never-watched')

        def overflow_result(event, cache_name, entry):
            return dict(event=event, cache=cache_name, snapshot=entry,
                        watch=watch_evidence(int(entry['page'], 16)))

        class Site(gdb.Breakpoint):
            def __init__(self, addr, fields):
                super().__init__('*%#x' % addr, gdb.BP_HARDWARE_BREAKPOINT, internal=True)
                self.addr = addr
                self.fields = fields

            def stop(self):
                nonlocal failure, stop_result
                _, kind, cache_reg, page_reg, node_reg = self.fields
                try:
                    cache = reg(cache_reg)
                    name, capacity = cache_info(cache)
                    if name is None:
                        return False
                    page, node = reg(page_reg), reg(node_reg)
                    entry = page_info(page)
                    partial, full, free = struct.unpack('<Q8xQ8xQ', read(node + 8, 40))
                    entry.update(seq=counts[name], event=kind, seconds=seconds(),
                                 pc=hex(self.addr), cache=hex(cache), capacity=capacity, node=hex(node),
                                 partial_head=hex(partial), full_head=hex(full), free_head=hex(free))
                    if kind in ('free-before-count', 'free-after-slot'):
                        entry.update(pending_active=reg('x7') & 0xffffffff, obj=hex(reg('x10')),
                                     freelist=hex(reg('x11')))
                    histories[name].append(entry)
                    counts[name] += 1

                    if kind in ('refill', 'grow'):
                        if entry['active'] == capacity:
                            full_pages[hex(page)] = dict(page=hex(page), cache=name, enter_kind=kind,
                                                         enter_seq=entry['seq'], seconds=entry['seconds'],
                                                         capacity=capacity, node=hex(node))
                            arm_watch(page, cache, name, capacity, node, kind, entry['seq'],
                                      entry['active'])
                        else:
                            full_pages.pop(hex(page), None)
                    elif kind == 'free-before-count':
                        full_pages.pop(hex(page), None)
                        rec = watched.get(page)
                        if rec is not None and not rec.get('leaving'):
                            rec['leaving'] = True
                            rec['leave_seq'] = entry['seq']
                            rec['leave_seconds'] = entry['seconds']
                            emit('full-leave', page=hex(page), cache=name, active=entry['active'],
                                 capacity=capacity, seq=entry['seq'])
                        if entry['active'] > capacity:
                            stop_result = overflow_result('active-overflow-before-free', name, entry)
                            return True
                    elif kind == 'free-after-slot':
                        rec = watched.get(page)
                        if rec is not None and rec.get('leaving'):
                            disarm_watch(page, 'left-full', entry['seq'])
                    elif kind == 'free-partial' and entry['active'] >= capacity:
                        stop_result = overflow_result('invalid-free-transition', name, entry)
                        return True
                except gdb.error as exc:
                    failure = str(exc)
                    return True
                return False

        try:
            for addr, opcode in [(BUG, 0xd4210000)] + [(a, s[0]) for a, s in SITES.items()]:
                if int.from_bytes(read(addr, 4), 'little') != opcode:
                    raise gdb.GdbError('Unexpected instruction at %#x' % addr)
            points.extend(Site(addr, fields) for addr, fields in SITES.items())
            points.append(gdb.Breakpoint('*%#x' % BUG, gdb.BP_HARDWARE_BREAKPOINT, internal=True))
            print('Tracing SLAB transitions with at most %d full-page active watchpoints; '
                  'Ctrl-C saves recent events and detaches.' % full_watch_limit, flush=True)
            try:
                gdb.execute('continue')
            except gdb.error as exc:
                failure = str(exc)
            if stop_result is not None:
                result = stop_result
                print(json.dumps(result), flush=True)
            elif reg('pc') == BUG:
                cache = reg('x27')
                name, _ = cache_info(cache)
                # Two branches share this BRK. LR identifies the refill path where x0 is the page.
                from_refill = reg('x30') == 0xffffff80081834ec
                page = reg('x0' if from_refill else 'x19')
                result = dict(event='assertion', cache=name, active=reg('x2') & 0xffffffff,
                              capacity=reg('x1') & 0xffffffff, from_refill=from_refill,
                              snapshot=page_info(page), watch=watch_evidence(page))
                if from_refill:
                    node = reg('x28')
                    result.update(node=hex(node), partial_head=hex(struct.unpack('<Q', read(node + 8, 8))[0]))
                print(json.dumps(result), flush=True)
            else:
                result = dict(event='stopped', pc=hex(reg('pc')), error=failure)
        finally:
            for page in list(watched):
                disarm_watch(page, 'trace-end')
            json.dump(dict(result=result, counts=counts,
                           watch=dict(limit=full_watch_limit, write_event_limit=write_event_limit,
                                      priority_pages=[hex(page) for page in sorted(priority_pages)],
                                      stats=watch_stats, total_write_hits=total_write_hits,
                                      records=watch_records, full_pages_final=list(full_pages.values())),
                           history={name: list(rows) for name, rows in histories.items()}), log, indent=2)
            log.write('\n')
            for point in points:
                point.delete()
            if inferior.is_valid() and inferior.pid:
                gdb.execute('detach')


trace()
