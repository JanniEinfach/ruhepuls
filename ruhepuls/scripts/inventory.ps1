# Reads the hardware and the settings that matter for performance. Changes nothing.
# Serial numbers are not collected. Every block that fails is listed under "errors".
# The parts run side by side, because some of these queries take several seconds.
param([Parameter(Mandatory)][ValidateSet('machine', 'network', 'state')][string]$Part)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$out = [ordered]@{}
$errors = @{}

function Add-Block([string]$Group, [string]$Name, [scriptblock]$Code) {
    if ($Group -ne $Part) { return }
    try { $out[$Name] = & $Code } catch { $errors[$Name] = $_.Exception.Message; $out[$Name] = $null }
}
function Get-Cim([string]$Class, [string]$Namespace = 'root/cimv2') { Get-CimInstance -Namespace $Namespace -ClassName $Class }
function Format-Day($Date) { if ($Date) { ([datetime]$Date).ToString('yyyy-MM-dd') } }

Add-Block 'machine' 'os' {
    $os = Get-Cim Win32_OperatingSystem
    $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    @{ caption = $os.Caption; build = [int]$os.BuildNumber; ubr = $cv.UBR; release = $cv.DisplayVersion; edition = $cv.EditionID
        arch = $os.OSArchitecture; installed = Format-Day $os.InstallDate
        boot = $os.LastBootUpTime.ToUniversalTime().ToString('o'); language = (Get-Culture).Name 
        pagefile = @(Get-Cim Win32_PageFileUsage | ForEach-Object { @{ path = $_.Name; mb = $_.AllocatedBaseSize } }) }
}
Add-Block 'machine' 'computer' {
    $c = Get-Cim Win32_ComputerSystem
    @{ maker = $c.Manufacturer; model = $c.Model; type = [int]$c.PCSystemType; memory = [long]$c.TotalPhysicalMemory
        hypervisor = [bool]$c.HypervisorPresent; domain = [bool]$c.PartOfDomain
        chassis = @((Get-Cim Win32_SystemEnclosure).ChassisTypes) }
}
Add-Block 'machine' 'battery' { @(Get-Cim Win32_Battery | ForEach-Object { @{ status = [int]$_.BatteryStatus; charge = [int]$_.EstimatedChargeRemaining } }) }
Add-Block 'machine' 'cpu' {
    @(Get-Cim Win32_Processor | ForEach-Object { @{ name = $_.Name.Trim(); maker = $_.Manufacturer; cores = [int]$_.NumberOfCores
                threads = [int]$_.NumberOfLogicalProcessors; mhz = [int]$_.MaxClockSpeed; about = $_.Description; l3_kb = [int]$_.L3CacheSize
                virtualization = [bool]$_.VirtualizationFirmwareEnabled } })
}
Add-Block 'machine' 'board' { $b = Get-Cim Win32_BaseBoard; @{ maker = $b.Manufacturer; model = $b.Product } }
Add-Block 'machine' 'bios' { $b = Get-Cim Win32_BIOS; @{ maker = $b.Manufacturer; version = $b.SMBIOSBIOSVersion; date = Format-Day $b.ReleaseDate } }
Add-Block 'machine' 'ram' {
    @{ slots = [int](Get-Cim Win32_PhysicalMemoryArray | Measure-Object MemoryDevices -Sum).Sum
        modules = @(Get-Cim Win32_PhysicalMemory | ForEach-Object { @{ bytes = [long]$_.Capacity; mts = [int]$_.Speed
                    running_mts = [int]$_.ConfiguredClockSpeed; slot = $_.DeviceLocator; bank = $_.BankLabel; maker = $_.Manufacturer
                    part = "$($_.PartNumber)".Trim(); type = [int]$_.SMBIOSMemoryType } }) }
}
Add-Block 'machine' 'gpus' {
    $class = 'HKLM:\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}'
    $sizes = @{}
    Get-ChildItem $class -ErrorAction SilentlyContinue | Where-Object PSChildName -Match '^\d{4}$' | ForEach-Object {
        $p = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
        if ($p.DriverDesc -and $p.'HardwareInformation.qwMemorySize') { $sizes[$p.DriverDesc] = [long]$p.'HardwareInformation.qwMemorySize' }
    }
    @(Get-Cim Win32_VideoController | ForEach-Object { @{ name = $_.Name; maker = $_.AdapterCompatibility; driver = $_.DriverVersion
                driver_date = Format-Day $_.DriverDate; pnp = $_.PNPDeviceID; memory = $sizes[$_.Name]; status = $_.Status
                active = [bool]$_.CurrentHorizontalResolution } })
}
Add-Block 'state' 'disks' {
    $system = (Get-Partition -DriveLetter $env:SystemDrive[0] | Get-Disk).Number
    @(Get-PhysicalDisk | ForEach-Object { @{ name = $_.FriendlyName; media = "$($_.MediaType)"; bus = "$($_.BusType)"; health = "$($_.HealthStatus)"
                bytes = [long]$_.Size; system = ($_.DeviceId -eq "$system") } })
}
Add-Block 'state' 'volumes' {
    @(Get-Volume | Where-Object { $_.DriveLetter -and $_.DriveType -eq 'Fixed' } | ForEach-Object { @{ letter = "$($_.DriveLetter)"; label = $_.FileSystemLabel
                fs = $_.FileSystem; bytes = [long]$_.Size; free = [long]$_.SizeRemaining } })
}
Add-Block 'network' 'adapters' {
    $route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
    @(Get-NetAdapter -Physical | ForEach-Object {
            $a = $_
            $props = @(Get-NetAdapterAdvancedProperty -InterfaceDescription $a.InterfaceDescription -AllProperties -ErrorAction SilentlyContinue |
                    Where-Object { $_.RegistryKeyword -and $_.DisplayName } | ForEach-Object { @{ key = $_.RegistryKeyword; label = $_.DisplayName; value = ($_.RegistryValue -join ',')
                            shown = $_.DisplayValue; default = $_.DefaultRegistryValue; default_shown = $_.DefaultDisplayValue
                            valid = @($_.ValidRegistryValues); valid_shown = @($_.ValidDisplayValues) } })
            @{ id = $a.InterfaceGuid; name = $a.Name; model = $a.InterfaceDescription; up = ($a.Status -eq 'Up'); bps = [long]$a.ReceiveLinkSpeed
                medium = [int]$a.NdisPhysicalMedium; driver = $a.DriverVersion; driver_date = "$($a.DriverDate)"; driver_maker = $a.DriverProvider
                pnp = $a.PnPDeviceID; main = ($a.ifIndex -eq $route.ifIndex); props = $props
                gateway = (Get-NetRoute -InterfaceIndex $a.ifIndex -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Select-Object -First 1).NextHop }
        })
}
Add-Block 'network' 'uplink' {
    $route = Get-NetRoute -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue | Sort-Object { $_.RouteMetric + $_.InterfaceMetric } | Select-Object -First 1
    if ($route) { $a = Get-NetAdapter -InterfaceIndex $route.ifIndex -IncludeHidden; @{ name = $a.Name; model = $a.InterfaceDescription; gateway = $route.NextHop; virtual = [bool]$a.Virtual } }
}
Add-Block 'network' 'tcp' {
    $t = Get-NetTCPSetting -SettingName Internet; $o = Get-NetOffloadGlobalSetting
    @{ autotuning = "$($t.AutoTuningLevelLocal)"; rss = "$($o.ReceiveSideScaling)"; rsc = "$($o.ReceiveSegmentCoalescing)"; chimney = "$($o.Chimney)" }
}
Add-Block 'machine' 'audio' { @(Get-Cim Win32_SoundDevice | ForEach-Object { @{ name = $_.Name; maker = $_.Manufacturer; status = $_.Status } }) }
Add-Block 'machine' 'monitors' {
    @(Get-Cim WmiMonitorID root/wmi | ForEach-Object { @{ instance = $_.InstanceName
                name = -join ($_.UserFriendlyName | Where-Object { $_ } | ForEach-Object { [char]$_ }) } })
}
Add-Block 'state' 'security' {
    $d = Get-Cim Win32_DeviceGuard root/Microsoft/Windows/DeviceGuard
    $av = @(Get-Cim AntiVirusProduct root/SecurityCenter2 | ForEach-Object { @{ name = $_.displayName; active = ((($_.productState -shr 12) -band 0xF) -eq 1) } })
    @{ vbs = [int]$d.VirtualizationBasedSecurityStatus; running = @($d.SecurityServicesRunning); configured = @($d.SecurityServicesConfigured); antivirus = $av
        secure_boot = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State' -ErrorAction SilentlyContinue).UEFISecureBootEnabled }
}
Add-Block 'state' 'updates' {
    @{ reboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending') -or
        (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired')
        latest = Format-Day ((Get-Cim Win32_QuickFixEngineering | Where-Object InstalledOn | Sort-Object InstalledOn | Select-Object -Last 1).InstalledOn) }
}
Add-Block 'network' 'delivery' { @{ mode = "$((Get-DOConfig).DownloadMode)" } }
Add-Block 'state' 'events' {
    $since = (Get-Date).AddDays(-30)
    $wanted = @(
        @{ key = 'sudden_off'; provider = 'Microsoft-Windows-Kernel-Power'; id = 41 }, @{ key = 'bluescreen'; provider = 'Microsoft-Windows-WER-SystemErrorReporting'; id = 1001 },
        @{ key = 'hardware'; provider = 'Microsoft-Windows-WHEA-Logger'; id = 1, 17, 18, 19, 20, 46, 47 }, @{ key = 'display_reset'; provider = 'Display'; id = 4101 },
        @{ key = 'disk'; provider = 'disk'; id = 7, 11, 51, 153 })
    $counts = @{}
    foreach ($w in $wanted) {
        try { $found = @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = $w.provider; Id = $w.id; StartTime = $since } -ErrorAction Stop) }
        catch { if ($_.FullyQualifiedErrorId -match 'NoMatchingEventsFound') { $found = @() } elseif ($_.Exception.Message -match 'provider|Anbieter') { continue } else { throw } }
        $counts[$w.key] = @{ count = $found.Count; last = $(if ($found) { $found[0].TimeCreated.ToUniversalTime().ToString('o') }) }
    }
    $oldest = Get-WinEvent -LogName System -Oldest -MaxEvents 1
    $counts['since'] = $(if ($oldest.TimeCreated -gt $since) { $oldest.TimeCreated } else { $since }).ToUniversalTime().ToString('o')
    $counts
}
$out['errors'] = $errors
$out | ConvertTo-Json -Depth 8 -Compress
