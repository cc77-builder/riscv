# A short-lived host memory feed for one WSL lab. No WSL or OS settings change.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$RunDir,
    [Parameter(Mandatory=$true)][int]$MaxMinutes,
    [string]$UntilJobs = ''
)
$ErrorActionPreference = 'Stop'
if ($MaxMinutes -lt 1 -or $MaxMinutes -gt 1440) { throw 'Invalid duration' }
if (!(Test-Path -LiteralPath (Join-Path $RunDir 'jobs'))) { throw 'Missing lab' }
Add-Type -AssemblyName Microsoft.VisualBasic
$computer = New-Object Microsoft.VisualBasic.Devices.ComputerInfo
$until = [DateTime]::UtcNow.AddMinutes($MaxMinutes)
$feed = Join-Path $RunDir 'host.memory'
$stop = Join-Path $RunDir 'host.stop'
$exits = @()
if ($UntilJobs) {
    foreach ($jobName in $UntilJobs.Split(',')) {
        if ($jobName -notmatch '^[a-zA-Z0-9_-]+$') { throw 'Invalid job name' }
        $jobPath = Join-Path (Join-Path $RunDir 'jobs') $jobName
        if (!(Test-Path -LiteralPath (Join-Path $jobPath 'pid'))) { throw 'Missing job' }
        $exits += (Join-Path $jobPath 'exit')
    }
}
while (([DateTime]::UtcNow -lt $until) -and !(Test-Path -LiteralPath $stop)) {
    $wsl = Get-Process -Name vmmemWSL -ErrorAction Stop
    $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $available = [int]($computer.AvailablePhysicalMemory / 1MB)
    $working = [int]($wsl.WorkingSet64 / 1MB)
    [IO.File]::WriteAllText($feed, "$now $available $working $PID")
    if ($exits.Count -and !($exits | Where-Object { !(Test-Path -LiteralPath $_) })) {
        $state = Get-Content -LiteralPath (Join-Path $RunDir 'budget.state') -Raw | ConvertFrom-Json
        if ($state.workers -eq 0 -and !$state.exclusive -and [Math]::Abs($now - $state.time) -lt 12) {
            [IO.File]::WriteAllText($stop, "Completed $UntilJobs")
            break
        }
    }
    Start-Sleep -Seconds 4
}
