"""Capture the first visible-to-black transition without changing guest state."""
import base64
import gzip
import json
import re
import time


def ppm_is_black(path):
    magic, geometry, depth, pixels = path.read_bytes().split(b'\n', 3)
    width, height = map(int, geometry.split())
    if magic != b'P6' or depth != b'255' or len(pixels) != width * height * 3:
        raise ValueError('unexpected QEMU screendump format')
    return not any(pixels)


def viewer_status(raw):
    row = re.search(rb'^RAMFB_(?:SUBMITTED|RETAINED) [^\r\n]+', raw, re.M)
    return row[0].decode('ascii') if row else ''


def read_ap_snapshot(vm, path):
    # Cap serial output. A truncated gzip stream is rejected, never classified.
    cmd = (f"echo FX30_PIX_BEGIN; gzip -c < {path} | "
           "openssl enc -base64 | sed -n '1,2048p'; echo FX30_PIX_END")
    raw, _ = vm.run(cmd, timeout=20)
    lines = raw.splitlines()
    payload = b''.join(line for line in
                       lines[lines.index(b'FX30_PIX_BEGIN')+1:lines.index(b'FX30_PIX_END')]
                       if re.fullmatch(rb'[A-Za-z0-9+/=]{1,64}', line))
    snapshot = gzip.decompress(base64.b64decode(payload, validate=True))
    if len(snapshot) != 639458 or not snapshot.startswith(b'HOSDAP02'):
        raise ValueError('unexpected AP snapshot format')
    return snapshot


def describe_ap(snapshot):
    def field(start, size):
        return int.from_bytes(snapshot[start:start+size], 'little')

    pixels = memoryview(snapshot)[-640*480*2:].cast('H')
    return {'seq': field(8, 8), 'pixel_source': field(120, 8), 'bitmap_id': field(16, 4),
            'physical': hex(field(32, 8)), 'update': hex(field(56, 4)),
            'visible_rgb_over_black': any(v & 15 and v & 0xfff0 for v in pixels)}


class DisplayDebug:
    def __init__(self, run, pin_ap=False):
        self.run = run
        self.last_lit = None
        self.captured = False
        self.next_poll = 0
        self.previous = run / 'display-debug-last-lit.ppm'
        self.scratch = run / 'display-debug-poll.ppm'
        self.pin_ap = pin_ap
        self.pin_ready = False
        self.pin_path = '/tmp/fx30-display-debug-last-lit.bin'

    def poll(self, vm):
        if self.captured or time.monotonic() < self.next_poll:
            return
        vm.screendump(self.scratch)
        self.observe(vm, self.scratch)

    def observe(self, vm, path):
        self.next_poll = time.monotonic() + 5
        if self.captured:
            return
        if not ppm_is_black(path):
            self.last_lit = path.name
            self.previous.write_bytes(path.read_bytes())
            if self.pin_ap:
                # The producer publishes immutable snapshots with rename. Pin the
                # inode without copying pixels through the serial console each time.
                self.pin_ready = False
                try:
                    _, rc = vm.run('ln -f /tmp/headless-osd-frame.bin ' + self.pin_path,
                                   timeout=4)
                    self.pin_ready = rc == 0
                except (OSError, RuntimeError):
                    pass
        elif self.last_lit is not None:
            self.captured = True
            (self.run / 'display-debug-first-black.ppm').write_bytes(path.read_bytes())
            self.capture(vm, path)

    def capture(self, vm, path):
        report = {'last_lit': self.last_lit, 'first_black': path.name,
                  'console_offset': vm.console.stat().st_size,
                  'monotonic': time.monotonic()}
        status_cmd = 'cat /tmp/ramfb-viewer.status'
        try:
            before = viewer_status(vm.run(status_cmd, timeout=8)[0])
            report['viewer_before'] = before
            address = re.search(r'\bscanout=(0x[0-9a-f]+)\b', before)
            if address and int(address[1], 16) in (0x41e100000, 0x41e300000):
                scanout = self.run / 'display-debug-scanout.xrgb'
                vm.qmp('pmemsave', {'val': int(address[1], 16), 'size': 640 * 480 * 4,
                                    'filename': str(scanout.resolve())})
                report['scanout_all_zero'] = not any(scanout.read_bytes())
            vm.screendump(self.run / 'display-debug-confirm.ppm')
            report['confirm_black'] = ppm_is_black(self.run / 'display-debug-confirm.ppm')
            snapshot = read_ap_snapshot(vm, '/tmp/headless-osd-frame.bin')
            (self.run / 'display-debug-ap.bin').write_bytes(snapshot)
            report['ap'] = describe_ap(snapshot)
        except Exception as exc:
            report['capture_error'] = str(exc)
        finally:
            try:
                report['viewer_after'] = viewer_status(vm.run(status_cmd, timeout=8)[0])
                report['viewer_unchanged'] = bool(report.get('viewer_before') and
                                                  report['viewer_before'] == report['viewer_after'])
            except Exception as exc:
                report['viewer_after_error'] = str(exc)
            if self.pin_ready:
                try:
                    earlier = read_ap_snapshot(vm, self.pin_path)
                    (self.run / 'display-debug-ap-last-lit.bin').write_bytes(earlier)
                    report['ap_at_last_lit_sample'] = describe_ap(earlier)
                except Exception as exc:
                    report['ap_last_lit_error'] = str(exc)
            (self.run / 'display-debug.json').write_text(json.dumps(report, indent=2) + '\n')
            print('DISPLAY_DEBUG_FIRST_BLACK', self.run / 'display-debug.json', flush=True)
