# Start times that Windows recorded itself. Needs administrator rights.
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
try {
    $events = @(Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-Diagnostics-Performance/Operational'; Id = 100 } -MaxEvents 12 -ErrorAction Stop)
    $rows = @($events | ForEach-Object {
            $data = @{}; ([xml]$_.ToXml()).Event.EventData.Data | ForEach-Object { $data[$_.Name] = $_.'#text' }
            @{ at = $_.TimeCreated.ToUniversalTime().ToString('o'); total_ms = [int]$data.BootTime; main_ms = [int]$data.MainPathBootTime }
        })
    @{ starts = $rows } | ConvertTo-Json -Compress -Depth 4
} catch {
    if ($_.FullyQualifiedErrorId -match 'NoMatchingEventsFound') { '{"starts":[]}' } else { @{ error = $_.Exception.Message } | ConvertTo-Json -Compress }
}
