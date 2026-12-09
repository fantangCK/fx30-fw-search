#!/usr/bin/env python3
"""FX30 keypad: type keys here, they queue into the camera navigator.

Arrow keys = direction pad, Enter = ENTER, m = MENU, f = FN,
h = shutter half, s = shutter full, t = delete/trash, d = dump screen, q = quit keypad.
Keys queue up in /tmp/navq/ and execute in order - type ahead freely.
"""
import os
import sys
import time
import tty
import termios

QDIR = '/tmp/navq'
ARROWS = {'\x1b[A': 'UP', '\x1b[B': 'DOWN', '\x1b[C': 'RIGHT', '\x1b[D': 'LEFT'}
KEYS = {'\r': 'ENTER', '\n': 'ENTER', 'm': 'MENU', 'M': 'MENU',
        'f': 'FN', 'F': 'FN', 'h': 'SHUTTER_HALF', 'H': 'SHUTTER_HALF',
        't': 'DELETE', 'T': 'DELETE',
        's': 'SHUTTER', 'S': 'SHUTTER', 'd': 'DUMP', 'D': 'DUMP', 'p': 'PROBE', 'P': 'PROBE', 'v': 'EXPOSURE_MODE', 'V': 'EXPOSURE_MODE',
        'w': 'UP', 'a': 'LEFT', 'x': 'DOWN', 'e': 'RIGHT',
        '1': 'RAW:1a5', '2': 'RAW:1f4', '3': 'RAW:3e8', '4': 'RAW:1a7', '5': 'RAW:1a9',
        '6': 'RAW:1b2', '7': 'RAW:7092', '8': 'RAW:7098', '9': 'RAW:70a1'}


def send(cmd):
    os.makedirs(QDIR, exist_ok=True)
    name = os.path.join(QDIR, '%020d' % (time.time_ns(),))
    with open(name, 'w') as f:
        f.write(cmd)


def main():
    print('FX30 keypad (queue): arrows/enter/m/f/h/s/t/d, q quits keypad', flush=True)
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch in ('q', 'Q'):
                break
            if ch == '\x1b':
                seq = ch + sys.stdin.read(2)
                cmd = ARROWS.get(seq)
                if cmd:
                    send(cmd)
                    print(cmd, flush=True)
                continue
            cmd = KEYS.get(ch)
            if cmd:
                send(cmd)
                print(cmd, flush=True)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    print('keypad closed', flush=True)


if __name__ == '__main__':
    main()
