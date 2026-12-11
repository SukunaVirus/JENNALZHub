param(
    [switch]$SkipVenv,
    [switch]$SkipInstaller
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Push-Location $Root
try {
    $Version = (Get-Content -LiteralPath (Join-Path $Root 'VERSION') -Raw).Trim()
    $PythonExe = $null
    $BasePythonCommand = Get-Command python -ErrorAction Stop
    $BasePythonExe = $BasePythonCommand.Source

    if ($SkipVenv) {
        $PythonExe = $BasePythonExe
    } else {
        $venvDir = Join-Path $Root '.venv-build'
        $venvPython = Join-Path $venvDir 'Scripts\python.exe'
        $recreateVenv = $false

        if (Test-Path -LiteralPath $venvPython) {
            $existingInfo = (& $venvPython -c "import sys, struct; print('.'.join(map(str, sys.version_info[:2])) + '|' + str(struct.calcsize('P') * 8))").Trim()
            if ($LASTEXITCODE -ne 0 -or $existingInfo -notmatch '^3\.(12|13)\|64$') {
                Write-Host "Existing build environment is not supported ($existingInfo); recreating it..." -ForegroundColor Yellow
                $recreateVenv = $true
            }
        } else {
            $recreateVenv = $true
        }

        if ($recreateVenv) {
            if (Test-Path -LiteralPath $venvDir) {
                Remove-Item -LiteralPath $venvDir -Recurse -Force
            }
            Write-Host 'Creating isolated Python 3.12/3.13 build environment...' -ForegroundColor Cyan
            & $BasePythonExe -m venv $venvDir
            if ($LASTEXITCODE -ne 0) {
                throw 'Could not create the build virtual environment. Install Python 3.12 or 3.13 x64 first.'
            }
        }
        $PythonExe = $venvPython
    }

    $pythonInfo = (& $PythonExe -c "import sys, struct; print('.'.join(map(str, sys.version_info[:2])) + '|' + str(struct.calcsize('P') * 8))").Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Could not inspect Python build environment.' }
    if ($pythonInfo -notmatch '^3\.(12|13)\|64$') {
        throw "Python 3.12 or 3.13 x64 is required. Detected: $pythonInfo"
    }

    Write-Host "Building JENNALZHub v$Version with $PythonExe" -ForegroundColor Cyan
    & $PythonExe -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw 'pip upgrade failed.' }
    & $PythonExe -m pip install -r (Join-Path $Root 'requirements-build.txt')
    if ($LASTEXITCODE -ne 0) { throw 'Runtime/build dependency installation failed.' }
    & $PythonExe -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'pip dependency check failed.' }
    $ArtifactRoot = Join-Path $Root 'artifacts'
    New-Item -ItemType Directory -Path $ArtifactRoot -Force | Out-Null
    $BuildDependencySnapshot = Join-Path $ArtifactRoot 'BUILD_DEPENDENCIES.txt'
    & $PythonExe -m pip freeze | Set-Content -LiteralPath $BuildDependencySnapshot -Encoding UTF8

    $DistRoot = Join-Path $Root 'dist'
    $AppDist = Join-Path $DistRoot 'JENNALZHub'
    $ShellDist = Join-Path $DistRoot 'shell'
    $BuildRoot = Join-Path $Root 'build'
    $ArtifactRoot = Join-Path $Root 'artifacts'
    New-Item -ItemType Directory -Path $DistRoot,$BuildRoot,$ArtifactRoot -Force | Out-Null
    if (Test-Path -LiteralPath $AppDist) { Remove-Item -LiteralPath $AppDist -Recurse -Force }
    if (Test-Path -LiteralPath $ShellDist) { Remove-Item -LiteralPath $ShellDist -Recurse -Force }

    $Src = Join-Path $Root 'src'
    $Icon = Join-Path $Root 'assets\brand\JENNALZHub.ico'
    $MainArgs = @(
        '-m','PyInstaller','--noconfirm','--clean','--onedir','--windowed',
        '--contents-directory','.',
        '--name','JENNALZHub',
        '--icon',$Icon,
        '--distpath',$DistRoot,
        '--workpath',(Join-Path $BuildRoot 'main'),
        '--specpath',(Join-Path $BuildRoot 'spec'),
        '--add-data',((Join-Path $Src 'aurora.py') + ';.'),
        '--add-data',((Join-Path $Src 'WIN_HUB_CLICK.wav') + ';.'),
        '--add-data',((Join-Path $Src 'WIN_HUB_SWIPE.wav') + ';.'),
        '--add-data',((Join-Path $Src 'WIN_HUB_THEME.ogg') + ';.'),
        '--hidden-import','numpy',
        '--hidden-import','PIL.ImageTk',
        '--hidden-import','pygame._sdl2.controller',
        '--collect-all','pygame',
        '--collect-all','numpy',
        '--collect-all','pycaw',
        '--collect-all','comtypes',
        (Join-Path $Src 'win_hub.py')
    )
    & $PythonExe @MainArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed while building JENNALZHub.exe.' }

    # Build the optional shell supervisor as a small self-contained helper.
    $ShellArgs = @(
        '-m','PyInstaller','--noconfirm','--clean','--onefile','--noconsole',
        '--name','JENNALZHubShell','--icon',$Icon,
        '--distpath',$ShellDist,
        '--workpath',(Join-Path $BuildRoot 'shell'),
        '--specpath',(Join-Path $BuildRoot 'shell-spec'),
        (Join-Path $PSScriptRoot 'jennalz_hub_shell.py')
    )
    & $PythonExe @ShellArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed while building JENNALZHubShell.exe.' }

    $ShellExe = Join-Path $ShellDist 'JENNALZHubShell.exe'
    if (-not (Test-Path -LiteralPath $ShellExe)) { throw 'JENNALZHubShell.exe was not produced.' }
    Copy-Item -LiteralPath $ShellExe -Destination (Join-Path $AppDist 'JENNALZHubShell.exe') -Force
    Copy-Item -LiteralPath (Join-Path $Root 'scripts') -Destination $AppDist -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $Root 'assets') -Destination $AppDist -Recurse -Force
    Copy-Item -LiteralPath (Join-Path $Root 'README_PORTABLE.txt') -Destination $AppDist -Force
    Copy-Item -LiteralPath (Join-Path $Root 'config_templates') -Destination $AppDist -Recurse -Force

    $portable = Join-Path $ArtifactRoot 'JENNALZ-HUB-Portable-x64.zip'
    if (Test-Path -LiteralPath $portable) { Remove-Item -LiteralPath $portable -Force }
    Compress-Archive -Path (Join-Path $AppDist '*') -DestinationPath $portable -CompressionLevel Optimal
    Write-Host "Portable package created: $portable" -ForegroundColor Green

    if (-not $SkipInstaller) {
        $isccCandidates = @(
            (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 7\ISCC.exe'),
            (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'),
            (Join-Path $env:ProgramFiles 'Inno Setup 7\ISCC.exe'),
            (Join-Path $env:ProgramFiles 'Inno Setup 6\ISCC.exe')
        ) | Where-Object { $_ -and (Test-Path -LiteralPath $_) }
        $isccCommand = Get-Command ISCC.exe -ErrorAction SilentlyContinue
        $iscc = if ($isccCommand) { $isccCommand.Source } elseif ($isccCandidates.Count -gt 0) { $isccCandidates[0] } else { $null }
        if (-not $iscc) {
            throw 'Inno Setup 6 or 7 was not found. Install Inno Setup, or use -SkipInstaller to build the portable package only.'
        }
        $iss = Join-Path $Root 'installer\JENNALZHub.iss'
        & $iscc "/DSourceDir=$AppDist" "/DAppVersion=$Version" $iss
        if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed while building the Windows installer.' }
        Write-Host 'Windows installer created in artifacts\.' -ForegroundColor Green
    }

    # Record source hashes so a release can be tied to the exact code used.
    $manifest = @()
    foreach ($file in @('src\win_hub.py','src\aurora.py','src\win_hub_shell.py')) {
        $path = Join-Path $Root $file
        $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        $manifest += "$hash  $file"
    }
    $manifest | Set-Content -LiteralPath (Join-Path $ArtifactRoot 'SOURCE_SHA256SUMS.txt') -Encoding UTF8
    Write-Host "JENNALZHub v$Version build completed." -ForegroundColor Green
    Write-Host "Outputs: $ArtifactRoot" -ForegroundColor Cyan
}
finally {
    Pop-Location
}
