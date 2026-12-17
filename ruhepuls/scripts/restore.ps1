# System Restore: creating a restore point, switching protection on for the system drive, listing
# the existing points. All of this needs administrator rights.
param(
    [Parameter(Mandatory)][ValidateSet('create', 'enable', 'list')][string]$Action,
    [string]$Label = 'Ruhepuls'
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore'
$frequency = 'SystemRestorePointCreationFrequency'

function Get-Points {
    @(Get-ComputerRestorePoint -ErrorAction SilentlyContinue | ForEach-Object {
            @{
                number = [int]$_.SequenceNumber
                label  = $_.Description
                at     = [Management.ManagementDateTimeConverter]::ToDateTime($_.CreationTime).ToUniversalTime().ToString('o')
            }
        })
}

try {
    switch ($Action) {
        'list' { $answer = @{ points = Get-Points } }
        'enable' {
            Enable-ComputerRestore -Drive "$env:SystemDrive\"
            $answer = @{ enabled = $true }
        }
        'create' {
            # Windows makes at most one restore point per 24 hours unless this documented value says
            # otherwise. It is put back right afterwards.
            $before = (Get-ItemProperty $key -ErrorAction SilentlyContinue).$frequency
            $newest = (Get-Points | ForEach-Object { $_.number } | Measure-Object -Maximum).Maximum
            Set-ItemProperty $key $frequency 0 -Type DWord
            try { Checkpoint-Computer -Description $Label -RestorePointType MODIFY_SETTINGS -WarningAction Stop }
            finally {
                if ($null -eq $before) { Remove-ItemProperty $key $frequency -ErrorAction SilentlyContinue }
                else { Set-ItemProperty $key $frequency $before -Type DWord }
            }
            $point = Get-Points | Sort-Object { $_.number } | Select-Object -Last 1
            if (-not $point -or $point.number -le [int]$newest) { throw 'Windows did not create a new restore point' }
            $answer = @{ created = $true; point = $point }
        }
    }
    $answer | ConvertTo-Json -Compress -Depth 4
} catch {
    @{ error = $_.Exception.Message } | ConvertTo-Json -Compress
}
