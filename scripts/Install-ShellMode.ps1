# Installs JENNALZHub as the current Windows user's shell (advanced/optional).
# Does not require machine-wide changes. Existing backup is never overwritten.
$ErrorActionPreference = 'Stop'
$folder = Split-Path -Parent $MyInvocation.MyCommand.Path
$appFolder = Split-Path -Parent $folder
$shellExe = Join-Path $appFolder 'JENNALZHubShell.exe'
if (-not (Test-Path -LiteralPath $shellExe -PathType Leaf)) {
    throw "JENNALZHubShell.exe not found: $shellExe"
}

$runtime = Join-Path $env:LOCALAPPDATA 'WinHub'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
$backup = Join-Path $runtime 'winlogon-shell-backup.json'
$key = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon'
$startup = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Startup'
if (Test-Path -LiteralPath $startup) {
    foreach ($staleName in @('JENNALZ HUB.lnk', 'JENNALZ HUB.vbs', 'JENNALZHub.lnk', 'JENNALZHub.vbs')) {
        Remove-Item -LiteralPath (Join-Path $startup $staleName) -Force -ErrorAction SilentlyContinue
    }
}

if (-not (Test-Path -LiteralPath $backup)) {
    $existing = Get-ItemProperty -LiteralPath $key -Name 'Shell' -ErrorAction SilentlyContinue
    $hadValue = ($null -ne $existing) -and (-not [string]::IsNullOrWhiteSpace([string]$existing.Shell))
    $oldValue = if ($hadValue) { [string]$existing.Shell } else { 'explorer.exe' }
    [ordered]@{
        HadShellValue = $hadValue
        ShellValue = $oldValue
        SavedAt = (Get-Date).ToString('o')
        SavedBy = 'JENNALZHub installer'
    } | ConvertTo-Json | Set-Content -LiteralPath $backup -Encoding UTF8
}

New-Item -Path $key -Force | Out-Null
$shellCommand = '"' + $shellExe + '"'
New-ItemProperty -LiteralPath $key -Name 'Shell' -Value $shellCommand -PropertyType String -Force | Out-Null
Write-Host 'JENNALZHub shell mode enabled for the current Windows user.' -ForegroundColor Green
Write-Host "Shell:  $shellCommand"
Write-Host "Backup: $backup"
Write-Host 'Sign out and sign back in to apply the shell change.'
