<#
.SYNOPSIS
Installs Ruhepuls for the current user. No administrator rights are needed.

.DESCRIPTION
The script says what it is going to do and asks first. Then it
  1. checks the version of Windows and the processor,
  2. downloads the program from its release page and the Python runtime from python.org,
  3. compares both with their SHA-256 checksums and checks the signature of Python,
  4. copies them to %LOCALAPPDATA%\Programs\Ruhepuls,
  5. adds the command "ruhepuls", a Start menu entry and an entry under "Installed apps".
Nothing else is changed. Running it again installs an update and keeps your data.
To remove everything use "Installed apps" in Windows or uninstall.ps1 in the program folder.

.PARAMETER Source
Folder or zip of the program on this PC, instead of the download.

.PARAMETER Runtime
Zip of the Python runtime on this PC, instead of the download. The checksum has to match.

.PARAMETER Yes
Do not ask. For scripts.

.PARAMETER NoStart
Do not open the window afterwards.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File install.ps1

.EXAMPLE
powershell -ExecutionPolicy Bypass -File install.ps1 -Source .\ruhepuls-0.1.0.zip
#>
[CmdletBinding()]
param([string]$Source = '', [string]$Runtime = '', [switch]$Yes, [switch]$NoStart)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue' # the progress bar of Windows PowerShell slows downloads down
Set-StrictMode -Version 3

# These three lines are filled in when a release is built (tools/build.py)
$Repository = '@REPOSITORY@'
$ProgramVersion = '@VERSION@'
$ProgramHash = '@HASH@'

$Name = 'Ruhepuls'
$LeastBuild = 17763
$PythonVersion = '3.14.11'
$PythonHashes = @{
    amd64 = '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964'
    arm64 = 'e3468b4af2bec7dd6390a271f347213b1a18658b0bf33a9d2b73554a2fba536e'
}
$PythonSigner = 'CN=Python Software Foundation,'
$Target = Join-Path $env:LOCALAPPDATA "Programs\$Name"
$Data = Join-Path $env:LOCALAPPDATA $Name
$CommandFile = Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\ruhepuls.cmd'
$Shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) "$Name.lnk"
$UninstallKey = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Name"

$German = (Get-UICulture).TwoLetterISOLanguageName -eq 'de'
function T([string]$De, [string]$En) { if ($German) { $De } else { $En } }

function Stop-With([string]$Message) {
    Write-Host ''
    Write-Host $Message -ForegroundColor Red
    exit 1
}

function Get-Platform {
    if (-not [Environment]::Is64BitOperatingSystem) { Stop-With (T 'Ruhepuls braucht ein 64-Bit-Windows.' 'Ruhepuls needs a 64-bit edition of Windows.') }
    $build = [Environment]::OSVersion.Version.Build
    if ($build -lt $LeastBuild) {
        Stop-With (T "Ruhepuls braucht Windows 10 (Version 1809) oder neuer. Dein Build: $build." "Ruhepuls needs Windows 10 (version 1809) or later. Your build: $build.")
    }
    # The variable tells the truth even if this PowerShell itself runs emulated
    $machine = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager\Environment').PROCESSOR_ARCHITECTURE
    if ($machine -eq 'ARM64') { 'arm64' } else { 'amd64' }
}

function Get-File([string]$Address, [string]$Path) {
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    try { Invoke-WebRequest -Uri $Address -OutFile $Path -UseBasicParsing }
    catch { Stop-With ((T "Der Download ist fehlgeschlagen: $Address" "The download failed: $Address") + "`n$($_.Exception.Message)") }
}

function Assert-Hash([string]$Path, [string]$Expected) {
    $found = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($found -ne $Expected) {
        Stop-With ((T 'Die Prüfsumme stimmt nicht. Es wurde nichts installiert.' 'The checksum does not match. Nothing was installed.') + "`n$Path`n$found")
    }
}

function Stop-Running {
    $runtime = Join-Path $Target 'runtime'
    Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith("$runtime\", 'OrdinalIgnoreCase') } |
        ForEach-Object { $_ | Stop-Process -Force; $_.WaitForExit(5000) | Out-Null }
}

function Expand-Program([string]$From, [string]$To) {
    if (Test-Path -LiteralPath $From -PathType Container) {
        New-Item -ItemType Directory $To | Out-Null
        foreach ($part in 'start.py', 'ruhepuls') { Copy-Item -LiteralPath (Join-Path $From $part) $To -Recurse }
        Get-ChildItem $To -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
        $uninstaller = Join-Path $From 'installer\uninstall.ps1'
        if (-not (Test-Path -LiteralPath $uninstaller)) { $uninstaller = Join-Path $From 'uninstall.ps1' }
        Copy-Item -LiteralPath $uninstaller $To
    } else { Expand-Archive -LiteralPath $From $To }
    if (-not (Test-Path -LiteralPath (Join-Path $To 'start.py'))) { Stop-With (T "In $From steckt kein Ruhepuls." "There is no Ruhepuls in $From.") }
}

function Set-Entry([string]$Version) {
    $windowless = Join-Path $Target 'runtime\pythonw.exe'
    $start = Join-Path $Target 'app\start.py'
    $icon = Join-Path $Target 'app\ruhepuls\web\icon.ico'

    # Without a command the window opens, everything else goes to the command line. The variable
    # instead of the real path keeps user names with special characters out of the batch file.
    $base = '%LOCALAPPDATA%\Programs\' + $Name
    $lines = '@echo off', ('if "%~1"=="" (start "" "{0}\runtime\pythonw.exe" -I -X utf8 "{0}\app\start.py") else ("{0}\runtime\python.exe" -I -X utf8 "{0}\app\start.py" %*)' -f $base)
    Set-Content -LiteralPath $CommandFile -Value $lines -Encoding Ascii

    $link = (New-Object -ComObject WScript.Shell).CreateShortcut($Shortcut)
    $link.TargetPath = $windowless
    $link.Arguments = "-I -X utf8 `"$start`""
    $link.WorkingDirectory = $Target
    $link.IconLocation = $icon
    $link.Save()

    $size = [int]((Get-ChildItem $Target -Recurse -File | Measure-Object Length -Sum).Sum / 1KB)
    New-Item $UninstallKey -Force | Out-Null
    $uninstall = "powershell.exe -ExecutionPolicy Bypass -File `"$Target\app\uninstall.ps1`""
    $values = @{ DisplayName = $Name; DisplayVersion = $Version; DisplayIcon = $icon; InstallLocation = $Target; UninstallString = $uninstall; Publisher = "$Name project"; URLInfoAbout = "https://github.com/JanniEinfach/ruhepuls" }
    foreach ($entry in $values.GetEnumerator()) { Set-ItemProperty $UninstallKey $entry.Key $entry.Value }
    foreach ($entry in @{ EstimatedSize = $size; NoModify = 1; NoRepair = 1 }.GetEnumerator()) { Set-ItemProperty $UninstallKey $entry.Key $entry.Value -Type DWord }
}

# ------------------------------------------------------------------------------ start

$platform = Get-Platform
$local = [bool]$Source
if (-not $local -and $Repository.StartsWith('@')) {
    Stop-With (T 'Dieses Skript stammt nicht aus einer Veröffentlichung. Gib mit -Source den Programmordner an.' 'This script is not from a release. Name the program folder with -Source.')
}
$program = "https://github.com/$Repository/releases/download/v$ProgramVersion/ruhepuls-$ProgramVersion.zip"
$python = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-$platform.zip"
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

Write-Host ''
Write-Host $Name -ForegroundColor Cyan
Write-Host (T "Wird für $env:USERNAME installiert. Administratorrechte sind nicht nötig." "Will be installed for $env:USERNAME. Administrator rights are not needed.")
Write-Host ''
Write-Host (T '  Programm:    ' '  Program:     ') -NoNewline; Write-Host $(if ($local) { $Source } else { $program })
Write-Host (T '  Laufzeit:    ' '  Runtime:     ') -NoNewline; Write-Host $(if ($Runtime) { $Runtime } else { "$python (12 MB)" })
Write-Host (T '  Ordner:      ' '  Folder:      ') -NoNewline; Write-Host $Target
Write-Host (T '  Deine Daten: ' '  Your data:   ') -NoNewline; Write-Host $Data
Write-Host (T '  Dazu:         Befehl "ruhepuls", Eintrag im Startmenü und unter "Installierte Apps"' '  Also:         command "ruhepuls", entries in the Start menu and under "Installed apps"')
if ($admin) { Write-Host (T '  Hinweis: Diese PowerShell läuft als Administrator. Das ist nicht nötig.' '  Note: this PowerShell runs as administrator. That is not necessary.') -ForegroundColor Yellow }
Write-Host ''
if (-not $Yes) {
    $answer = Read-Host (T 'Installieren? [j/N]' 'Install? [y/N]')
    if ($answer -notmatch '^\s*(j|ja|y|yes)\s*$') { Stop-With (T 'Abgebrochen. Es wurde nichts geändert.' 'Cancelled. Nothing was changed.') }
}

$work = Join-Path ([IO.Path]::GetTempPath()) "ruhepuls-$([guid]::NewGuid().ToString('n'))"
New-Item -ItemType Directory $work | Out-Null
try {
    if (-not $local) {
        Write-Host (T 'Programm wird geladen ...' 'Downloading the program ...')
        $Source = Join-Path $work 'program.zip'
        Get-File $program $Source
        Assert-Hash $Source $ProgramHash
    }
    if (-not $Runtime) {
        Write-Host (T 'Python wird geladen ...' 'Downloading Python ...')
        $Runtime = Join-Path $work 'python.zip'
        Get-File $python $Runtime
    }
    Assert-Hash $Runtime $PythonHashes[$platform]

    Write-Host (T 'Wird eingerichtet ...' 'Setting up ...')
    $fresh = "$Target.new"
    $old = "$Target.old"
    foreach ($folder in $fresh, $old) { if (Test-Path -LiteralPath $folder) { Remove-Item -LiteralPath $folder -Recurse -Force } }
    New-Item -ItemType Directory $fresh -Force | Out-Null
    Expand-Program (Resolve-Path -LiteralPath $Source).ProviderPath (Join-Path $fresh 'app')
    Expand-Archive -LiteralPath $Runtime (Join-Path $fresh 'runtime')
    $signature = Get-AuthenticodeSignature (Join-Path $fresh 'runtime\python.exe')
    if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate.Subject.StartsWith($PythonSigner)) {
        Stop-With (T 'Die Signatur von Python stimmt nicht. Es wurde nichts installiert.' 'The signature of Python is not valid. Nothing was installed.')
    }
    $version = & (Join-Path $fresh 'runtime\python.exe') -I -X utf8 (Join-Path $fresh 'app\start.py') --version
    if ($LASTEXITCODE -or $version -notmatch '^Ruhepuls (\S+)$') { Stop-With (T 'Der Probelauf ist gescheitert. Es wurde nichts installiert.' 'The test run failed. Nothing was installed.') }
    $version = $Matches[1]

    # Only now is an older version replaced. If that fails, it comes back.
    Stop-Running
    if (Test-Path -LiteralPath $Target) { Move-Item -LiteralPath $Target $old }
    try { Move-Item -LiteralPath $fresh $Target }
    catch { if (Test-Path -LiteralPath $old) { Move-Item -LiteralPath $old $Target }; throw }
    Set-Entry $version
    if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Recurse -Force -ErrorAction SilentlyContinue }
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath "$Target.new") { Remove-Item -LiteralPath "$Target.new" -Recurse -Force -ErrorAction SilentlyContinue }
}

Write-Host ''
Write-Host (T "Ruhepuls $version ist installiert." "Ruhepuls $version is installed.") -ForegroundColor Green
if (Get-Command ruhepuls -ErrorAction SilentlyContinue) {
    Write-Host (T 'Starten: "ruhepuls" eingeben oder das Startmenü öffnen. Hilfe: "ruhepuls --help".' 'Start it with "ruhepuls" or from the Start menu. Help: "ruhepuls --help".')
} else {
    Write-Host (T 'Starten: über das Startmenü. Der Befehl "ruhepuls" geht erst, wenn dieser Ordner im PATH steht:' 'Start it from the Start menu. The command "ruhepuls" only works once this folder is in your PATH:')
    Write-Host "  $(Split-Path $CommandFile)"
}
if (-not $NoStart) { Start-Process (Join-Path $Target 'runtime\pythonw.exe') -ArgumentList "-I -X utf8 `"$Target\app\start.py`"" }
