# Windows' own maintenance tools. Needs administrator rights. The output goes through as it is.
param([Parameter(Mandatory)][ValidateSet('check', 'repair', 'cleanup')][string]$Action)
switch ($Action) {
    'check' { dism.exe /Online /Cleanup-Image /ScanHealth /English; $first = $LASTEXITCODE; sfc.exe /verifyonly }
    'repair' { dism.exe /Online /Cleanup-Image /RestoreHealth /English; $first = $LASTEXITCODE; sfc.exe /scannow }
    'cleanup' { dism.exe /Online /Cleanup-Image /StartComponentCleanup /English; $first = $LASTEXITCODE }
}
Write-Output "RESULT $first $LASTEXITCODE"
