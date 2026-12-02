# Mini FRR lab WITHOUT containerlab (Windows/Docker Desktop friendly).
# Two FRR 10.2.1 routers named like containerlab nodes (clab-core-r1/r2), linked over a
# docker network so the r1<->r2 eBGP/OSPF from configs/frr/* comes up for real.
#   .\shared\lab\containerlab\frr-docker-lab.ps1 up
#   .\shared\lab\containerlab\frr-docker-lab.ps1 down
param([ValidateSet("up", "down")][string]$Action = "up")
$ErrorActionPreference = "Stop"
$img = "quay.io/frrouting/frr:10.2.1"
$cfg = Join-Path $PSScriptRoot "configs\frr"
$net = "netauto-frr-p2p"

if ($Action -eq "down") {
    foreach ($r in "r1", "r2") { docker rm -f "clab-core-$r" 2>$null | Out-Null }
    docker network rm $net 2>$null | Out-Null
    "FRR mini-lab removed"
    exit 0
}

if (-not (docker network ls --format "{{.Name}}" | Select-String -SimpleMatch -Quiet $net)) {
    docker network create --subnet 10.99.12.0/24 $net | Out-Null
}
foreach ($r in "r1", "r2") {
    docker rm -f "clab-core-$r" 2>$null | Out-Null
    docker run -d --name "clab-core-$r" --hostname $r --privileged `
        -v "$cfg\$r\daemons:/etc/frr/daemons:ro" -v "$cfg\$r\frr.conf:/etc/frr/frr.conf:ro" $img | Out-Null
    docker network connect $net "clab-core-$r"   # becomes eth1; FRR assigns 10.0.12.x/30 on it
}
"FRR mini-lab up: clab-core-r1, clab-core-r2 (eBGP 65001<->65002 over eth1)"
