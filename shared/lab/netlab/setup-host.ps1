<#
.SYNOPSIS
  One-time Windows side of NetLab: give WSL2 enough RAM/CPU for network labs.

.DESCRIPTION
  Writes %UserProfile%\.wslconfig (backing up any existing file) so WSL2 gets
  11 GB RAM, 10 logical CPUs, 8 GB swap and nested virtualization. Then restart WSL:
      wsl --shutdown
  Run:  powershell -ExecutionPolicy Bypass -File shared\lab\netlab\setup-host.ps1
  Tune with -MemoryGB / -Processors (16 GB PC: keep MemoryGB at 11 or below).
#>
param(
    [ValidateRange(4, 256)][int]$MemoryGB = 11,
    [ValidateRange(2, 64)][int]$Processors = 10,
    [ValidateRange(0, 64)][int]$SwapGB = 8
)
$ErrorActionPreference = 'Stop'

$totalGB = [math]::Floor((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
$lp = (Get-CimInstance Win32_Processor | Measure-Object NumberOfLogicalProcessors -Sum).Sum
if ($MemoryGB -gt ($totalGB - 4)) {
    throw "MemoryGB=$MemoryGB leaves less than 4 GB for Windows (host has $totalGB GB)."
}
if ($Processors -gt $lp) { $Processors = $lp }

$path = Join-Path $env:USERPROFILE '.wslconfig'
if (Test-Path $path) {
    $backup = "$path.bak-$(Get-Date -Format yyyyMMdd-HHmmss)"
    Copy-Item $path $backup
    Write-Host "Backed up existing .wslconfig to $backup"
}

@"
# Written by Network_Automation_LABS/shared/lab/netlab/setup-host.ps1
[wsl2]
memory=${MemoryGB}GB
processors=$Processors
swap=${SwapGB}GB
nestedVirtualization=true
# keep the VM (and running labs) up when no WSL window is open; default stops it after ~60 s idle
vmIdleTimeout=-1
"@ | Set-Content -Path $path -Encoding ascii

Write-Host "Wrote $path (memory=${MemoryGB}GB processors=$Processors swap=${SwapGB}GB)."
Write-Host 'Apply it with:  wsl --shutdown   (closes all WSL windows and Docker Desktop''s engine)'
