#Requires -Version 5.1
<#
.SYNOPSIS
  Scan and uninstall third-party libusbK driver packages on Windows.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\uninstall-libusbk.ps1

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\tools\uninstall-libusbk.ps1 -Execute
#>
param(
    [switch]$Execute,
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Test-Administrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-Administrator)) {
    Write-Host "[FAIL] 需要管理员 PowerShell。"
    Write-Host "右键 PowerShell，选择“以管理员身份运行”。"
    exit 1
}

Write-Host "[STEP] 扫描 FX30 相关 USB 设备"
$cameraDevices = @(Get-PnpDevice -ErrorAction SilentlyContinue | Where-Object {
    $_.InstanceId -match 'VID_054C&PID_(0E0E|0336|02A9)'
})

if ($cameraDevices.Count -eq 0) {
    Write-Host "[INFO] 当前没有检测到 FX30 相关 USB 设备。"
} else {
    $cameraDevices | ForEach-Object {
        Write-Host ("  " + $_.InstanceId + "  " + $_.FriendlyName)
    }
}

Write-Host "[STEP] 扫描第三方 libusbK 驱动包"
try {
    $drivers = @(Get-WindowsDriver -Online | Where-Object {
        ($_.ProviderName -match 'libusbk') -or
        ($_.OriginalFileName -match 'libusbk') -or
        ($_.ClassName -match 'libusbk')
    })
} catch {
    Write-Host "[FAIL] Get-WindowsDriver 执行失败: $($_.Exception.Message)"
    exit 1
}

if ($drivers.Count -eq 0) {
    Write-Host "[OK] 没有发现第三方 libusbK 驱动包。"
    exit 0
}

Write-Host "发现 $($drivers.Count) 个 libusbK 驱动包："
foreach ($driver in $drivers) {
    Write-Host "  $($driver.Driver)"
    Write-Host "    Provider: $($driver.ProviderName)"
    Write-Host "    Original: $($driver.OriginalFileName)"
    Write-Host "    Class:    $($driver.ClassName)"
}

Write-Host ""
Write-Host "注意：删除驱动包会让使用 libusbK 的设备回退或重新安装驱动。"
Write-Host "如果其他设备也使用 libusbK，请先确认影响范围。"

if (-not $Execute) {
    Write-Host ""
    Write-Host "[SCAN] 当前只是扫描，没有修改系统。"
    Write-Host "确认执行时重新运行并添加 -Execute。"
    exit 0
}

if (-not $Force) {
    $answer = Read-Host "输入 YES 确认卸载，其他输入取消"
    if ($answer -ne "YES") {
        Write-Host "已取消。"
        exit 0
    }
}

$failed = $false
foreach ($driver in $drivers) {
    Write-Host "[STEP] 删除 $($driver.Driver)"
    & pnputil.exe /delete-driver $driver.Driver /uninstall /force
    if ($LASTEXITCODE -ne 0) {
        $failed = $true
        Write-Host "[FAIL] 删除失败: $($driver.Driver)"
    } else {
        Write-Host "[OK] 已删除: $($driver.Driver)"
    }
}

if ($failed) {
    Write-Host "[FAIL] 至少一个驱动包删除失败。"
    exit 1
}

Write-Host "[OK] libusbK 驱动包已卸载。重新插拔相机后 Windows 会重新识别设备。"
exit 0
