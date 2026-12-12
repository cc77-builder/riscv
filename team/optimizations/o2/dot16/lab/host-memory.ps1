# A short-lived host memory feed for one WSL lab. No WSL or OS settings change.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$RunDir,
    [Parameter(Mandatory=$true)][int]$MaxMinutes
)
$ErrorActionPreference = 'Stop'
if ($MaxMinutes -lt 1 -or $MaxMinutes -gt 1440) { throw 'Invalid duration' }
if (!(Test-Path -LiteralPath (Join-Path $RunDir 'jobs'))) { throw 'Missing lab' }
Add-Type -AssemblyName Microsoft.VisualBasic
$computer = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
$until = [DateTime]::UtcNow.AddMinutes($MaxMinutes)
$feed = Join-Path $RunDir 'host.memory'
$stop = Join-Path $RunDir 'host.stop'
while (([DateTime]::UtcNow -lt $until) -and !(Test-Path -LiteralPath $stop)) {
    $wsl = Get-Process -Name vmmemWSL -ErrorAction Stop
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $available = [int]($computer.AvailablePhysicalMemory / 1MB)
    $working = [int]($wsl.WorkingSet64 / 1MB)
    [IO.File]::WriteAllText($feed, "$now $available $working $PID")
    Start-Sleep -Seconds 4
}
