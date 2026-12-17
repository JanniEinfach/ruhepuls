<#
.SYNOPSIS
Removes Ruhepuls from this user account.

.DESCRIPTION
Removes the program, the command "ruhepuls", the Start menu entry and the entry under
"Installed apps". Changes you made to Windows with Ruhepuls stay as they are: undo them first under
"History" if you want them back. Your data (history, measurements, files in the holding area) stays
unless you ask for its removal.

.PARAMETER RemoveData
Also removes the history and the measurements. Files in the holding area are never removed.

.PARAMETER Yes
Do not ask. For scripts.
#>
[CmdletBinding()]
param([switch]$RemoveData, [switch]$Yes)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3
$Name = 'Ruhepuls'
$Target = Join-Path $env:LOCALAPPDATA "Programs\$Name"
$Data = Join-Path $env:LOCALAPPDATA $Name
$German = (Get-UICulture).TwoLetterISOLanguageName -eq 'de'
function T([string]$De, [string]$En) { if ($German) { $De } else { $En } }

function Get-ActiveChanges {
    # Which changes of this program are still in effect?
    try {
        $python = Join-Path $Target 'runtime\python.exe'
        $answer = & $python -I -X utf8 (Join-Path $Target 'app\start.py') history --json 2>$null | Out-String
        @($answer | ConvertFrom-Json | ForEach-Object { $_ } | Where-Object status -EQ 'applied').Count
    } catch { 0 }
}

Write-Host ''
Write-Host (T "$Name wird entfernt." "$Name will be removed.") -ForegroundColor Cyan
$active = Get-ActiveChanges
if ($active) {
    Write-Host (T "$active Änderungen an Windows sind noch aktiv und bleiben es. Willst du sie zurückhaben, mach sie zuerst unter `"Verlauf`" rückgängig." "$active changes to Windows are still in effect and stay. To get the old values back, undo them first under `"History`".") -ForegroundColor Yellow
}
if (-not $Yes) {
    $answer = Read-Host (T 'Entfernen? [j/N]' 'Remove? [y/N]')
    if ($answer -notmatch '^\s*(j|ja|y|yes)\s*$') { Write-Host (T 'Abgebrochen.' 'Cancelled.'); exit 1 }
    if (-not $RemoveData) {
        $answer = Read-Host (T 'Auch Verlauf und Messungen löschen? [j/N]' 'Delete history and measurements as well? [y/N]')
        $RemoveData = $answer -match '^\s*(j|ja|y|yes)\s*$'
    }
}

$runtime = Join-Path $Target 'runtime'
Get-Process python, pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith("$runtime\", 'OrdinalIgnoreCase') } |
    ForEach-Object { $_ | Stop-Process -Force; $_.WaitForExit(5000) | Out-Null }

Remove-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\ruhepuls.cmd') -ErrorAction SilentlyContinue
Remove-Item -LiteralPath (Join-Path ([Environment]::GetFolderPath('Programs')) "$Name.lnk") -ErrorAction SilentlyContinue

if ($RemoveData -and (Test-Path -LiteralPath $Data)) {
    $stash = Join-Path $Data 'stash'
    if ((Test-Path -LiteralPath $stash) -and (Get-ChildItem -LiteralPath $stash -Recurse -File -Force | Select-Object -First 1)) {
        Write-Host (T "Im Zwischenlager liegen noch Dateien von dir. Deine Daten bleiben deshalb hier: $Data" "There are still files of yours in the holding area. Your data therefore stays here: $Data") -ForegroundColor Yellow
    } else { Remove-Item -LiteralPath $Data -Recurse -Force }
}

# PowerShell has read this script completely, so the folder it lies in can go as well
Set-Location $env:TEMP
if (Test-Path -LiteralPath $Target) { Remove-Item -LiteralPath $Target -Recurse -Force }
Remove-Item "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$Name" -Recurse -ErrorAction SilentlyContinue
Write-Host (T "$Name ist entfernt." "$Name has been removed.") -ForegroundColor Green
if (-not $Yes) { Read-Host (T 'Enter schließt das Fenster' 'Press Enter to close the window') | Out-Null }
