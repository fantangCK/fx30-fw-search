#!/usr/bin/env python3
"""Run one bounded original-firmware UI acceptance attempt; retain its console and frame."""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
KIT=ROOT/'runtime/analysis'
sys.path.insert(0,str(KIT))
from fx30_qemu import Guest, ppm_to_png

p=argparse.ArgumentParser()
p.add_argument('--seconds',type=int,default=60)
p.add_argument('--smp',type=int,default=1)
p.add_argument('--name',default='ui')
p.add_argument('--key',action='append',default=[],choices=['MENU','FN','ENTER','UP','DOWN','LEFT','RIGHT','EXPOSURE_MODE','SHUTTER','SHUTTER_HALF'])
p.add_argument('--hold-ms',type=int,default=1000)
p.add_argument('--settle-ms',type=int,default=2000,help='bounded delay after each original key press/release pair')
p.add_argument('--burst-config',action='store_true',help='use the explicitly staged virtual BK4 burst configuration')
p.add_argument('--appfw-burst',action='store_true',help='use the derived appFw native burst-menu profile')
p.add_argument('--ntsc',action='store_true',help='require the independently staged FX30 NTSC seed')
p.add_argument('--hevc30',action='store_true',help='require the derived native HEVC30/25 appFw profile')
p.add_argument('--pixel-shift',action='store_true',help='require the derived original 4/16-shot Pixel Shift menu profile')
p.add_argument('--movie-focus',action='store_true',help='require the derived burst-v7 appFw Movie Focus Mode profile')
p.add_argument('--raw-menu',action='store_true',help='require the derived appFw RAW File Type menu profile')
p.add_argument('--pilot',action='store_true',help='require the official Pilot-fx30 DT_INIT hook profile')
p.add_argument('--display',default='none',help='QEMU display backend, e.g. none or gtk,gl=off')
a=p.parse_args()
if sum((a.burst_config,a.appfw_burst,a.hevc30,a.pixel_shift,a.movie_focus,a.raw_menu)) > 1:
    p.error('select one of --burst-config, --appfw-burst, --hevc30, --pixel-shift, --movie-focus or --raw-menu')
if 'EXPOSURE_MODE' in a.key and not a.pixel_shift:
    p.error('EXPOSURE_MODE requires the staged --pixel-shift input profile')
if not 50 <= a.hold_ms <= 5000: p.error('--hold-ms must be 50..5000')
if not 100 <= a.settle_ms <= 5000: p.error('--settle-ms must be 100..5000')
assets=json.loads((KIT/'ui-assets.json').read_text())
staged=assets.get('burst_config',{}).get('enabled',False)
if staged != a.burst_config:
    p.error('staging/run profile mismatch; run FX30_BURST_CONFIG=%d tools/stage-ui.py first' % a.burst_config)
if assets.get('ntsc_seed',{}).get('enabled',False) != a.ntsc:
    p.error('staging/run NTSC mismatch; run FX30_NTSC=%d tools/stage-ui.py first' % a.ntsc)
appfw_staged=assets.get('appfw_burst',{}).get('enabled',False)
if appfw_staged != a.appfw_burst:
    p.error('staging/run appFw profile mismatch; run FX30_APPFW_BURST=%d tools/stage-ui.py first' % a.appfw_burst)
if assets.get('appfw_hevc30',{}).get('enabled',False) != a.hevc30:
    p.error('staging/run HEVC mismatch; run FX30_HEVC30=%d tools/stage-ui.py first' % a.hevc30)
if assets.get('appfw_pixel_shift',{}).get('enabled',False) != a.pixel_shift:
    p.error('staging/run pixel-shift mismatch; run FX30_PIXEL_SHIFT=%d tools/stage-ui.py first' % a.pixel_shift)
if assets.get('appfw_movie_focus',{}).get('enabled',False) != a.movie_focus:
    p.error('staging/run movie-focus mismatch; run FX30_MOVIE_FOCUS=%d tools/stage-ui.py first' % a.movie_focus)
if assets.get('appfw_rawmenu',{}).get('enabled',False) != a.raw_menu:
    p.error('staging/run raw-menu mismatch; run FX30_RAW_MENU=%d tools/stage-ui.py first' % a.raw_menu)
if assets.get('appfw_pilot',{}).get('enabled',False) != a.pilot:
    p.error('staging/run pilot mismatch; run FX30_PILOT=%d tools/stage-ui.py first' % a.pilot)
cpio=KIT/'ui.cpio'
if cpio.stat().st_size != assets['cpio']['size']:
    p.error('staged CPIO size differs from ui-assets.json; restage before running')
with cpio.open('rb') as stream:
    digest=hashlib.file_digest(stream,'sha256').hexdigest()
if digest != assets['cpio']['sha256']:
    p.error('staged CPIO SHA-256 differs from ui-assets.json; restage before running')
run=KIT/'menu-runs'/(time.strftime('%Y%m%d-%H%M%S-')+a.name)
with Guest(run, KIT/'ui.cpio', smp=a.smp, display=a.display, extra_cmdline='fx30.run=1 memrsv=0x00020000@0x41d000000:uc fullsystem.sound-owner=1 memrsv=0x00500000@0x41e100000:uc memrsv=0x00160000@0x41c000000:uc fullsystem.pin-control-memory=1 memrsv=0x00002000@0x500000000:uc') as vm:
    (run/'ui-assets.json').write_text(json.dumps(assets,indent=2,sort_keys=True)+'\n')
    vm.wait_ready(180)
    print('GUEST_READY',run,flush=True)
    fault=False
    end=time.monotonic()+a.seconds
    while time.monotonic()<end:
        text=vm.console.read_text(errors='replace')
        if 'Exception>' in text or 'Kernel panic' in text:
            print('FIRMWARE_FAULT',flush=True)
            fault=True
            break
        time.sleep(1)
    input_failure=False
    for index,key in enumerate(a.key if not fault else []):
        vm.screendump(run/('before-%02d.ppm'%index))
        ppm_to_png(run/('before-%02d.ppm'%index),run/('before-%02d.png'%index))
        codes={'MENU':'1ab','FN':'7095','ENTER':'1ac','UP':'3','DOWN':'30','LEFT':'15','RIGHT':'1af','EXPOSURE_MODE':'71c7','SHUTTER':'a7','SHUTTER_HALF':'1f1'}
        for status in (1,0):
            command=("echo '%s %d' > /tmp/fx30-key.request.new; "
                     "mv /tmp/fx30-key.request.new /tmp/fx30-key.request; "
                     "sleep %s; tries=0; "
                     "while test -e /tmp/fx30-key.request && test $tries -lt 50; do "
                     "sleep 0.1; tries=$((tries + 1)); done; "
                     "test ! -e /tmp/fx30-key.request"%(codes[key],status,a.hold_ms/1000))
            out,rc=vm.run(command,timeout=15)
            print('KEY',key,status,'consumed_rc',rc,flush=True)
            if rc:
                input_failure=True
                print('INPUT_MAILBOX_NOT_CONSUMED',key,status,flush=True)
                break
        time.sleep(a.settle_ms/1000)
        vm.screendump(run/('after-%02d.ppm'%index))
        ppm_to_png(run/('after-%02d.ppm'%index),run/('after-%02d.png'%index))
        if input_failure: break
    diagnostic_failure=False
    try:
        if fault: raise RuntimeError('Firmware exception; original console retained')
        diag='echo FINAL_DIAG; cat /tmp/menu-load.log; cat /tmp/im.log; cat /tmp/ramfb.log; cat /tmp/ramfb-viewer.status; cat /tmp/ramfb-viewer.log; P=$(pidof im.elf); echo FX30_PRODUCT_COLUMN; /simulation/menu-readmem /proc/$P/mem 0x47d20b0 4 appFw.so; echo FX30_PENDING_INPUT; cat /tmp/fx30-key.request; echo FX30_FINAL_THREAD_WAITS; for t in /proc/$P/task/*; do read N < $t/comm; read W < $t/wchan; echo $t $N $W; done; ls -l /tmp/headless*'
        if a.pilot:
            diag+=('; echo PILOT_EVIDENCE_BEGIN; ls -l /usr/lib/pilot_fx30.so; ls -l /tmp_wbshd/; '
                   'cat /tmp/pilot-fx30-stub-ready.txt; cat /tmp/pilot-fx30-stub-onmount.txt; '
                   'echo PILOT_BOOT_TRACE; od -A x -t x1 /tmp_wbshd/pilot-fx30-boot.bin; echo PILOT_EVIDENCE_END')
        out,rc=vm.run(diag,timeout=15)
        (run/'ui-log.txt').write_bytes(out)
        print('FINAL_DIAG_RC',rc,flush=True)
        diagnostic_failure=rc != 0
    except Exception as exc:
        diagnostic_failure=True
        print('FINAL_DIAG_FAILED',str(exc),flush=True)
    vm.screendump(run/'screen.ppm')
    ppm_to_png(run/'screen.ppm',run/'screen.png')
    text=vm.console.read_text(errors='replace')
    if not fault and ('Exception>' in text or 'Kernel panic' in text):
        fault=True
        print('FIRMWARE_FAULT',flush=True)
    print('FRAME',run/'screen.png',flush=True)
if fault or input_failure or diagnostic_failure: raise SystemExit(1)
