$dirs = @(
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\msys64',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\qemu-build',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\qemu-git',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\qemu-tools-win',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\fwvenv',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\aarch64-sysroot',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\downloads',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\fx30-qemu\runtime\analysis\menu-runs',
 'E:\ProgramProject\Builder\fx30-fw-search\qemu\workspace\fx30-qemu\runtime\analysis\__pycache__',
 'E:\ProgramProject\Builder\fx30-fw-search\tools\qemu_build'
)
foreach ($d in $dirs) {
  if (Test-Path $d) { Write-Output "deleting $d"; Remove-Item -Recurse -Force $d -ErrorAction SilentlyContinue }
}
Remove-Item -Force 'E:\ProgramProject\Builder\fx30-fw-search\tools\debugfs_shim.py','E:\ProgramProject\Builder\fx30-fw-search\tools\fx30_qemu.py' -ErrorAction SilentlyContinue
Write-Output 'DONE'
