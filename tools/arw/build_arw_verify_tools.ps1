param(
    [string]$Compiler = "gcc"
)

$tools = @(
    @("sony_arw2_verify.c", "sony_arw2_verify.exe"),
    @("sony_arw_lossless_verify.c", "sony_arw_lossless_verify.exe")
)

$bin = Join-Path $PSScriptRoot "bin"
New-Item -ItemType Directory -Path $bin -Force -ErrorAction Stop | Out-Null

foreach ($tool in $tools) {
    $source = Join-Path $PSScriptRoot $tool[0]
    $output = Join-Path $bin $tool[1]
    if (-not (Test-Path $source)) {
        throw "missing source: $source"
    }
    & $Compiler -O3 -Wall -Wextra -o $output $source
    if ($LASTEXITCODE -ne 0) {
        throw "build failed for $($tool[0]) with exit code $LASTEXITCODE"
    }
    Write-Output "built $output"
}
