# Reads or sets advanced properties of network cards, the TCP receive window and the power switch
# of single devices. Stays open and answers one JSON line per JSON line, because starting
# PowerShell for every single value would take seconds. Ends as soon as its input is closed.
# Order:  {"action": "nic-get", "id": "...", "name": "...", "value": "..."}
# Answer: {"value": ...} or {"error": "..."}
# Setting needs administrator rights.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)

function Get-Card($order) {
    $card = Get-NetAdapter -IncludeHidden | Where-Object InterfaceGuid -EQ $order.id
    if (-not $card) { throw 'network card not found' }
    $card
}

function Get-CardProperty($card, [string]$name) {
    $property = Get-NetAdapterAdvancedProperty -InterfaceDescription $card.InterfaceDescription -AllProperties |
        Where-Object RegistryKeyword -EQ $name
    if (-not $property) { throw "property $name not found" }
    $property
}

function Get-PowerSwitch([string]$id) {
    $switch = Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable |
        Where-Object InstanceName -EQ $id
    if (-not $switch) { throw 'device power switch not found' }
    $switch
}

function Get-TcpLevel { "$((Get-NetTCPSetting -SettingName Internet).AutoTuningLevelLocal)" }

function Invoke-Order($order) {
    switch ($order.action) {
        'nic-get' { (Get-CardProperty (Get-Card $order) $order.name).RegistryValue -join ',' }
        'nic-set' {
            $card = Get-Card $order
            $property = Get-CardProperty $card $order.name
            if ($property.ValidRegistryValues -and $order.value -notin $property.ValidRegistryValues) {
                throw "value $($order.value) is not offered by the driver"
            }
            Set-NetAdapterAdvancedProperty -InterfaceDescription $card.InterfaceDescription `
                -RegistryKeyword $order.name -RegistryValue $order.value
            (Get-CardProperty $card $order.name).RegistryValue -join ','
        }
        'tcp-get' { Get-TcpLevel }
        'tcp-set' {
            if ($order.value -notin 'Normal', 'Disabled', 'Restricted', 'HighlyRestricted', 'Experimental') { throw 'unknown level' }
            $null = netsh.exe interface tcp set global "autotuninglevel=$($order.value.ToLowerInvariant())"
            if ($LASTEXITCODE) { throw 'netsh refused the change' }
            Get-TcpLevel
        }
        'power-list' {
            $names = @{}
            Get-CimInstance Win32_PnPEntity -Property DeviceID, Name, PNPClass | ForEach-Object { $names[$_.DeviceID] = $_ }
            , @(Get-CimInstance -Namespace root\wmi -ClassName MSPower_DeviceEnable | ForEach-Object {
                    $device = $names[($_.InstanceName -replace '_\d+$')]
                    @{ id = $_.InstanceName; name = "$($device.Name)"; class = "$($device.PNPClass)"; enabled = [bool]$_.Enable }
                })
        }
        'power-get' { [string](Get-PowerSwitch $order.id).Enable }
        'power-set' {
            Set-CimInstance -InputObject (Get-PowerSwitch $order.id) -Property @{ Enable = ($order.value -eq 'True') }
            [string](Get-PowerSwitch $order.id).Enable
        }
        default { throw 'unknown action' }
    }
}

while ($null -ne ($line = [Console]::In.ReadLine())) {
    try { $answer = @{ value = Invoke-Order ($line | ConvertFrom-Json) } }
    catch { $answer = @{ error = $_.Exception.Message } }
    [Console]::Out.WriteLine(($answer | ConvertTo-Json -Compress -Depth 4))
}
