param([switch]$OnlyIfJENNALZ)
$ErrorActionPreference = 'Stop'
$key = 'HKCU:\Software\Microsoft\Windows NT\CurrentVersion\Winlogon'
$backup = Join-Path $env:LOCALAPPDATA 'WinHub\winlogon-shell-backup.json'
$current = Get-ItemProperty -LiteralPath $key -Name 'Shell' -ErrorAction SilentlyContinue
$currentValue = if ($null -ne $current) { [string]$current.Shell } else { '' }

if ($OnlyIfJENNALZ -and $currentValue -notmatch '(?i)JENNALZHubShell\.exe') {
    Write-Host 'Current Windows shell is not JENNALZHub; no registry change was made.' -ForegroundColor Yellow
    exit 0
}

if (Test-Path -LiteralPath $backup) {
    $state = Get-Content -LiteralPath $backup -Raw | ConvertFrom-Json
    if ($state.HadShellValue) {
        New-Item -Path $key -Force | Out-Null
        New-ItemProperty -LiteralPath $key -Name 'Shell' -Value ([string]$state.ShellValue) -PropertyType String -Force | Out-Null
        Write-Host 'Previous per-user Windows shell restored.' -ForegroundColor Green
    } else {
        Remove-ItemProperty -LiteralPath $key -Name 'Shell' -ErrorAction SilentlyContinue
        Write-Host 'Per-user shell override removed; Windows default shell restored.' -ForegroundColor Green
    }
    Remove-Item -LiteralPath $backup -Force -ErrorAction SilentlyContinue
} else {
    if ($currentValue -match '(?i)JENNALZHubShell\.exe') {
        Remove-ItemProperty -LiteralPath $key -Name 'Shell' -ErrorAction SilentlyContinue
        Write-Host 'JENNALZHub shell override removed; Windows default shell restored.' -ForegroundColor Yellow
    } else {
        Write-Host 'No JENNALZHub shell override or backup found.' -ForegroundColor Yellow
    }
}

$explorer = Join-Path $env:WINDIR 'explorer.exe'
if (Test-Path -LiteralPath $explorer) {
    Start-Process -FilePath $explorer
    Write-Host 'Windows Explorer started. Sign out and sign back in to apply the restored shell at next logon.'
}
