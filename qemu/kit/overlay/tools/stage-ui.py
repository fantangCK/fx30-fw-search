#!/usr/bin/env python3
"""Install the FX30 UI port into the disposable generated guest filesystem."""
import sys
import shutil
import hashlib
import json
import subprocess
import importlib.util
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT/'runtime/analysis'
sys.path.insert(0, str(KIT))
from fx30_import import build_cpio, sha256_file
from fx30_session import setup_commands
from fx30_ntsc import make_ntsc_backup

root = KIT/'menu-root'
spec=importlib.util.spec_from_file_location('fx30_burst_config', ROOT/'tools/fx30-burst-config.py')
burst_module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(burst_module)
burst_enabled=os.environ.get('FX30_BURST_CONFIG') == '1'
burst_audit={'enabled':burst_enabled}
ntsc_enabled=os.environ.get('FX30_NTSC') == '1'
ntsc_audit={'enabled':ntsc_enabled}
if burst_enabled and ntsc_enabled:
    raise ValueError('FX30_BURST_CONFIG and FX30_NTSC seed overrides are mutually exclusive')
appfw_enabled=os.environ.get('FX30_APPFW_BURST') == '1'
hevc_enabled=os.environ.get('FX30_HEVC30') == '1'
hevc_compact=os.environ.get('FX30_HEVC_COMPACT') == '1'
pixel_enabled=os.environ.get('FX30_PIXEL_SHIFT') == '1'
focus_enabled=os.environ.get('FX30_MOVIE_FOCUS') == '1'
rawmenu_enabled=os.environ.get('FX30_RAW_MENU') == '1'
pilot_enabled=os.environ.get('FX30_PILOT') == '1'
pilot_audit={'enabled':pilot_enabled}
if pilot_enabled and (burst_enabled or hevc_enabled or pixel_enabled or focus_enabled):
    raise ValueError('FX30_PILOT currently composes only with FX30_RAW_MENU')
if hevc_compact and not hevc_enabled:
    raise ValueError('FX30_HEVC_COMPACT requires FX30_HEVC30')
combo = appfw_enabled and rawmenu_enabled and not (hevc_enabled or pixel_enabled or focus_enabled or burst_enabled)
if sum((burst_enabled, appfw_enabled, hevc_enabled, pixel_enabled, focus_enabled, rawmenu_enabled)) > 1 and not combo:
    raise ValueError('select one of FX30_BURST_CONFIG, FX30_APPFW_BURST, FX30_HEVC30, FX30_PIXEL_SHIFT, FX30_MOVIE_FOCUS or FX30_RAW_MENU')
spec=importlib.util.spec_from_file_location('patch_appfw_burst', ROOT/'tools/patch-appfw-burst.py')
appfw_module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(appfw_module)
appfw_audit={'enabled':appfw_enabled}
hevc_audit={'enabled':hevc_enabled}
pixel_audit={'enabled':pixel_enabled}
focus_audit={'enabled':focus_enabled}
rawmenu_audit={'enabled':rawmenu_enabled}
appfw_target=root/'usr/lib/appFw.so'
original_appfw=KIT/'ui-originals/appFw.so'
if not original_appfw.exists():
    if sha256_file(appfw_target) != appfw_module.APPFW_SHA256:
        raise ValueError('no pristine appFw.so in ui-originals')
    shutil.copy2(appfw_target,original_appfw)
derived_appfw=KIT/('appfw-rawmenu' if rawmenu_enabled else
                  'appfw-movie-focus' if focus_enabled else
                  'appfw-pixel-shift' if pixel_enabled else
                  'appfw-hevc30-compact' if hevc_compact else
                  'appfw-hevc30' if hevc_enabled else 'appfw-burst')/'appFw.so'
derived_manifest=derived_appfw.parent/'manifest.json'
if hevc_enabled or pixel_enabled or focus_enabled:
    if derived_manifest.is_symlink():
        raise ValueError('refusing a symlink derived manifest')
    for protected in (original_appfw, derived_appfw, appfw_target):
        if derived_manifest.resolve() == protected.resolve() or (
                derived_manifest.exists() and protected.exists() and derived_manifest.samefile(protected)):
            raise ValueError('derived manifest aliases firmware')
if sha256_file(original_appfw) != appfw_module.APPFW_SHA256:
    raise ValueError('pristine appFw.so identity mismatch')
for output_path in (derived_appfw, appfw_target):
    if output_path.is_symlink() or output_path.resolve() == original_appfw.resolve():
        raise ValueError('refusing appFw output alias: %s' % output_path)
    if output_path.exists() and output_path.samefile(original_appfw):
        raise ValueError('refusing appFw hardlink output: %s' % output_path)
if appfw_enabled:
    patched,appfw_audit=appfw_module.patch_bytes(original_appfw.read_bytes())
    derived_appfw.parent.mkdir(exist_ok=True)
    derived_appfw.write_bytes(patched)
    if derived_appfw.read_bytes() != patched:
        raise ValueError('derived appFw.so readback mismatch')
    appfw_audit['enabled']=True
if hevc_enabled:
    spec=importlib.util.spec_from_file_location('patch_appfw_hevc30', ROOT/'tools/patch-appfw-hevc30.py')
    hevc_module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hevc_module)
    patched,hevc_audit=(hevc_module.patch_bytes(original_appfw.read_bytes(),compact=True)
                        if hevc_compact else hevc_module.patch_bytes(original_appfw.read_bytes()))
    derived_appfw.parent.mkdir(exist_ok=True)
    derived_appfw.write_bytes(patched)
    if derived_appfw.read_bytes() != patched:
        raise ValueError('derived HEVC appFw.so readback mismatch')
    hevc_audit['enabled']=True
    derived_manifest.write_text(json.dumps(hevc_audit,indent=2,sort_keys=True)+'\n')
if pixel_enabled:
    spec=importlib.util.spec_from_file_location('patch_appfw_pixel_shift', ROOT/'tools/patch-appfw-pixel-shift.py')
    pixel_module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pixel_module)
    patched,pixel_audit=pixel_module.patch_bytes(original_appfw.read_bytes())
    derived_appfw.parent.mkdir(exist_ok=True)
    derived_appfw.write_bytes(patched)
    if derived_appfw.read_bytes() != patched:
        raise ValueError('derived pixel-shift appFw.so readback mismatch')
    pixel_audit['enabled']=True
    derived_manifest.write_text(json.dumps(pixel_audit,indent=2,sort_keys=True)+'\n')
if focus_enabled:
    spec=importlib.util.spec_from_file_location('patch_appfw_movie_focus', ROOT/'tools/patch-appfw-movie-focus.py')
    focus_module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(focus_module)
    burst_base,burst_base_audit=appfw_module.patch_bytes(original_appfw.read_bytes())
    patched,focus_audit=focus_module.patch_bytes(burst_base)
    focus_audit['burst_base']=burst_base_audit
    derived_appfw.parent.mkdir(exist_ok=True)
    derived_appfw.write_bytes(patched)
    if derived_appfw.read_bytes() != patched:
        raise ValueError('derived movie-focus appFw.so readback mismatch')
    focus_audit['enabled']=True
    derived_manifest.write_text(json.dumps(focus_audit,indent=2,sort_keys=True)+'\n')
if pilot_enabled:
    spec=importlib.util.spec_from_file_location('patch_appfw_pilot', ROOT/'tools/patch-appfw-pilot.py')
    pilot_module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot_module)
    base_bytes=original_appfw.read_bytes()
    patched,pilot_audit=pilot_module.patch_bytes(base_bytes, expected_sha256=pilot_module.APPFW_SHA256)
    pilot_derived=KIT/'appfw-pilot'/'appFw.so'
    if pilot_derived.is_symlink() or (pilot_derived.exists() and pilot_derived.samefile(original_appfw)):
        raise ValueError('refusing pilot appFw output alias')
    pilot_derived.parent.mkdir(exist_ok=True)
    pilot_derived.write_bytes(patched)
    if pilot_derived.read_bytes() != patched:
        raise ValueError('derived pilot appFw.so readback mismatch')
    pilot_audit['enabled']=True
    pilot_audit['chained_on']='pristine'
    (pilot_derived.parent/'manifest.json').write_text(json.dumps(pilot_audit,indent=2,sort_keys=True)+'\n')
if rawmenu_enabled:
    spec=importlib.util.spec_from_file_location('patch_appfw_rawmenu', ROOT/'tools/patch-appfw-rawmenu.py')
    rawmenu_module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rawmenu_module)
    if pilot_enabled:
        base_bytes=(KIT/'appfw-pilot'/'appFw.so').read_bytes()
    elif appfw_enabled:
        base_bytes=derived_appfw.read_bytes()
    else:
        base_bytes=original_appfw.read_bytes()
    patched,rawmenu_audit=rawmenu_module.patch_bytes(base_bytes, expected_sha256=(None if (appfw_enabled or pilot_enabled) else rawmenu_module.APPFW_SHA256))
    derived_appfw.parent.mkdir(exist_ok=True)
    derived_appfw.write_bytes(patched)
    if derived_appfw.read_bytes() != patched:
        raise ValueError('derived rawmenu appFw.so readback mismatch')
    rawmenu_audit['enabled']=True
    derived_manifest.write_text(json.dumps(rawmenu_audit,indent=2,sort_keys=True)+'\n')
if appfw_enabled or hevc_enabled or pixel_enabled or focus_enabled or rawmenu_enabled:
    appfw_source=derived_appfw
elif pilot_enabled:
    appfw_source=KIT/'appfw-pilot'/'appFw.so'
else:
    appfw_source=original_appfw
appfw_target.chmod(0o755)
shutil.copy2(appfw_source,appfw_target)
appfw_target.chmod(0o555)
if sha256_file(appfw_target) != sha256_file(appfw_source):
    raise ValueError('staged appFw.so readback mismatch')
pilotso_target=root/'usr/lib/pilot_fx30.so'
if pilot_enabled:
    pilotso_src=KIT/'pilot_fx30.so'
    if not pilotso_src.exists() or pilotso_src.is_symlink():
        raise ValueError('runtime/analysis/pilot_fx30.so missing; re-run install.sh')
    if pilotso_target.exists(): pilotso_target.chmod(0o755)
    shutil.copy2(pilotso_src,pilotso_target)
    pilotso_target.chmod(0o555)
else:
    if pilotso_target.exists():
        pilotso_target.chmod(0o755)
        pilotso_target.unlink()
for source in (KIT/'ui').iterdir():
    if source.is_file():
        shutil.copy2(source, root/'simulation'/source.name)

# Virtual nflasha1 contains only identity fields from the supplied update package.
import io, stat, struct
sys.path.insert(0,str(KIT/'vendor/fwtool'))
from fwtool.archive import UnixFile
from fwtool.archive.fat import writeFat, readFat
contents={'/DAT2':struct.pack('<I',0x11030082),'/DAT3':struct.pack('<I',0)}
image=io.BytesIO()
writeFat([UnixFile(n,len(v),315532800,stat.S_IFREG|0o444,0,0,io.BytesIO(v)) for n,v in contents.items()],4*1024*1024,image)
image.seek(0)
assert {f.path:f.contents.read() for f in readFat(image)}==contents
(root/'simulation/firmware-identity.fat').write_bytes(image.getvalue())
(root/'simulation/firmware-version.dat4').write_bytes(bytes([0x01,0x06]))

sound=root/'usr/share/avsystemsound/SysSound.bin'
assert hashlib.sha256(sound.read_bytes()).hexdigest()=='10e6e39db9807828f6dfcc0dd879e9250a6626b4b1efd5f5e23621b6652b2b72'
(root/'cp').mkdir(exist_ok=True)
shutil.copy2(sound,root/'cp/SysSound.bin')
# This disposable FAT backing also supplies the original RM initial-state protocol.
card=root/'simulation/ui-card.fat'
if not card.exists():
    assert shutil.disk_usage(root).free>1024*1024*1024
    with card.open('xb') as stream: stream.truncate(128*1024*1024)
    subprocess.run(['mkfs.fat','-F','16','-s','4','-S','512','-i','F0300601',str(card)],check=True)
subprocess.run(['fsck.fat','-n',str(card)],check=True,capture_output=True)

prefix = '\n'.join(['#!/bin/busybox sh', 'echo FX30_SESSION_START', *setup_commands()]) + '\n'
burst_image=root/'simulation/Backup-burst.bin'
if burst_enabled:
    patched,burst_audit=burst_module.make_burst_backup(
        (root/'seed-setting/Backup.bin').read_bytes(), burst_module.OFFICIAL_BACKUP_SHA256)
    burst_image.write_bytes(patched)
    burst_audit['enabled']=True
    before=prefix
    prefix=prefix.replace('insmod /usr/kmod/backup.ko',
        'cp /simulation/Backup-burst.bin /setting/Backup.bin\necho FX30_VIRTUAL_BURST_CONFIG_READY\ninsmod /usr/kmod/backup.ko',1)
    assert prefix != before, 'original backup module load was not found'
elif burst_image.exists():
    burst_image.unlink()
ntsc_image=root/'simulation/Backup-ntsc.bin'
if ntsc_enabled:
    patched,ntsc_audit=make_ntsc_backup((root/'seed-setting/Backup.bin').read_bytes())
    ntsc_image.write_bytes(patched)
    if ntsc_image.read_bytes() != patched:
        raise ValueError('NTSC seed readback mismatch')
    ntsc_audit['enabled']=True
    prefix=prefix.replace('insmod /usr/kmod/backup.ko',
        'cp /simulation/Backup-ntsc.bin /setting/Backup.bin\necho FX30_VIRTUAL_NTSC_READY\ninsmod /usr/kmod/backup.ko',1)
elif ntsc_image.exists():
    ntsc_image.unlink()
prefix = prefix.replace('LD_PRELOAD= /simulation/seed-power-on\n','')
prefix = prefix.replace('insmod /usr/kmod/upm.ko', 'LD_PRELOAD= /simulation/seed-power-on\ninsmod /usr/kmod/upm.ko')
# This file is generated; originals and BODYDATA remain read-only inputs.
settings = '''
echo FX30_SESSION_MODULES_DONE
mount -t cgroup -o cpuset nodev /dev/cgroup
for group in cpu0 cpu1 cpu2 cpu3rt cpu0_1 cpu0_1_2 cpu0_1_2_3rt; do
 mkdir -p /dev/cgroup/$group
 echo 0 > /dev/cgroup/$group/cpuset.mems
 echo 0 > /dev/cgroup/$group/cpuset.cpus
done
/simulation/seed-date-clock
mkdir -p /setting/updater /mnt
cp /simulation/firmware-version.dat4 /setting/updater/dat4
ln -sf /dev/ram1 /dev/nflasha1
dd if=/simulation/firmware-identity.fat of=/dev/ram1 bs=4096
echo FX30_IDENTITY_READY
# No private device configuration is imported; let the original service read zero pairings.
: > /setting/bt_conf.cnf
export QEMU_CAPID_SERVICE=1 QEMU_SA_ADDRESS_SERVICE=1 QEMU_HDMI_FORMAT_SERVICE=1
export QEMU_HDMI_PHOTO_SERVICE=1 QEMU_DISPLAY_INFO_SERVICE=1 QEMU_SUBSCRIPTION_SERVICE=1
export QEMU_DMM_SERVICE=1 QEMU_SOFTWARE_GPE=1 QEMU_GPE_RGBA4444=1
export QEMU_DISPLAY_SIZE=640x480,640x480 QEMU_DISPLAY_ASPECT=0,0
export MENU_CP_RELEASE_SERVICE=1 MENU_CP_TIME_SERVICE=1 MENU_CRYPT_LIB=1 MENU_DATE_SERVICE=1
export MENU_BUSPOWER=1
export MENU_HEADLESS_OSD=1 MENU_OSD_OBSERVE=1 MENU_FRAME_OBSERVE=1
export MENU_GUI_MODELS=virtual-inline-v1 QEMU_SOFTWARE_LZ77=1
export MENU_DMM_UNIT_CONFIG=1 MENU_PANEL_REVERSE=virtual MENU_DIG_LEVEL=virtual
export MENU_AUDIO_BOOT_CONFIG=1 MENU_PIN_CONNECTION=cold MENU_PIN_REGISTRY=1
export MENU_HDMI_BOOT_CONFIG=1 MENU_VDF_CONFIG=1

mkdir -p /log/qemu
/simulation/system-sound-owner || exit 1
export MENU_RM_FILE=1 A7C2_FILE_MEDIA_TEST=1 MENU_RM_FILE_SLOT=2
cp /simulation/ui-card.fat /image_mmca
export LD_PRELOAD="/simulation/menu-observe.so /simulation/file-media-config.so"
/usr/bin/bootin.elf 'target=qemu ' dmode=3 > /tmp/im.log 2>&1 &
unset LD_PRELOAD
echo FX30_SESSION_APP_STARTED
LD_PRELOAD= /simulation/ramfb-viewer > /tmp/ramfb.log 2>&1 &
(sleep 8; P=$(pidof im.elf); echo FX30_THREADS_BEGIN $P; for t in /proc/$P/task/*; do read N < $t/comm; read W < $t/wchan; read S < $t/syscall; echo $t $N $W $S; case $N in IMD-Default|IMD-RM) set -- $S; echo FX30_MEDIA_WAIT_OBJECT $N; /simulation/menu-readmem /proc/$P/mem $(( $2 - 1024 )) 2048;; esac; case $N in AppFw|SeqThreadPool0|SeqThreadPool1|SeqThreadPool2|SeqThreadPool3|SeqQueueCommon|IMD-Default|IMD-RM) set -- $S; echo FX30_STACK $N; /simulation/menu-readmem /proc/$P/mem "$8" 2048;; esac; done; echo FX30_THREADS_END; cat /proc/$P/maps) &
(sleep 12; echo UI_LOG_BEGIN; cat /tmp/menu-load.log; cat /tmp/im.log; cat /tmp/ramfb.log; echo UI_LOG_END) &
'''
if os.environ.get('FX30_CAPTURE_INPUT_PROBE') == '1':
    settings=settings.replace('export LD_PRELOAD=', 'export FX30_CAPTURE_INPUT_PROBE=1\nexport LD_PRELOAD=', 1)
if burst_enabled:
    settings=settings.replace('export LD_PRELOAD=', 'export FX30_BURST_CONFIG=1\nexport LD_PRELOAD=', 1)
    settings += '(sleep 8; /simulation/backup-dump 0x02cf013b 1; /simulation/backup-dump 0x02cf02ae 1) &\n'
if appfw_enabled or pixel_enabled or pilot_enabled:
    settings=settings.replace('export LD_PRELOAD=', 'export FX30_NATIVE_STILL=1\nexport LD_PRELOAD=', 1)
if pixel_enabled:
    settings=settings.replace('export LD_PRELOAD=', 'export FX30_PIXEL_SHIFT_OBSERVE=1\nexport LD_PRELOAD=', 1)
if ntsc_enabled or hevc_enabled:
    settings=settings.replace('export LD_PRELOAD=', 'export FX30_VIDEO_OBSERVE=1\nexport LD_PRELOAD=', 1)
    settings += '(sleep 8; /simulation/backup-dump 0x010704fd 1) &\n'
# OSAL module threads use the camera cpuset names while they are created.
cpuset=settings[settings.index('mount -t cgroup'):settings.index('/simulation/seed-date-clock')]
settings=settings.replace(cpuset,'')
(root/'simulation/session.sh').write_text(cpuset + prefix + settings)
# Restrict the preload to the app/session; boot helpers must run without it.
(root/'etc/ld.so.preload').write_text('')
# Keep all libraries available; select services via the firmware's own IMDB table.
spec=importlib.util.spec_from_file_location('port_baseline', ROOT/'tools/port-baseline.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
original=KIT/'ui-originals/libIMDB.so'
patched,audit=module.patch_imdb(original.read_bytes())
target=root/'usr/lib/libIMDB.so'
target.chmod(0o755); target.write_bytes(patched); target.chmod(0o555)
usb=KIT/'ui-originals/libUsbBusPower.so'
usb_target=root/'usr/lib/libUsbBusPower.so'
if usb_target.exists(): usb_target.chmod(0o755)
shutil.copy2(usb,usb_target)
output = KIT/'ui.cpio'
size=build_cpio(root,output)
manifest={'schema':1,'model':'0x11030082','version':'6.01',
          'source_libimdb_sha256':audit['input_sha256'],'libimdb_sha256':audit['output_sha256'],
          'services_masked':audit['services'],'restored_libs':['libUsbBusPower.so'],
          'burst_config':burst_audit,
          'ntsc_seed':ntsc_audit,
          'appfw_burst':appfw_audit,
          'appfw_hevc30':hevc_audit,
          'appfw_pixel_shift':pixel_audit,
          'appfw_movie_focus':focus_audit,
          'appfw_rawmenu':rawmenu_audit,
          'appfw_pilot':pilot_audit,
          'cpio':{'path':output.name,'size':size,'sha256':sha256_file(output)},
          'guest_files':{str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in [root/'cp/SysSound.bin',target,usb_target,*sorted((root/'simulation').glob('*.so')),
                                   *[root/'simulation'/n for n in ('system-sound-owner','ramfb-viewer','session.sh')]]}}
if burst_enabled:
    manifest['guest_files']['simulation/Backup-burst.bin']=sha256_file(burst_image)
if ntsc_enabled:
    manifest['guest_files']['simulation/Backup-ntsc.bin']=sha256_file(ntsc_image)
if appfw_enabled or hevc_enabled or pixel_enabled or focus_enabled or rawmenu_enabled or pilot_enabled:
    manifest['guest_files']['usr/lib/appFw.so']=sha256_file(appfw_target)
if pilot_enabled:
    manifest['guest_files']['usr/lib/pilot_fx30.so']=sha256_file(pilotso_target)
(KIT/'ui-assets.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print('UI_CPIO',size)
