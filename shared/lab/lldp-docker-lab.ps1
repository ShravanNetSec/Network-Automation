# Real LLDP between containers, on plain Docker (no containerlab), for P06.
#
#   sw-a --(lldp-ab)-- sw-b --(lldp-bc)-- sw-c
#
# Docker networks are Linux bridges, and Linux bridges do NOT forward LLDP frames
# (01:80:c2:00:00:0e, link-local) unless the bridge's group_fwd_mask has bit 14 set (0x4000).
# A privileged helper container in the Docker host's network namespace sets it.
# Lab trick only: never change bridge forwarding on shared/production hosts.
#
#   .\shared\lab\lldp-docker-lab.ps1 up | down
param([ValidateSet("up", "down")][string]$Action = "up")
$ErrorActionPreference = "Stop"
$img = "alpine:3.20.3"
$nets = @{ "netauto-lldp-ab" = "10.99.1.0/24"; "netauto-lldp-bc" = "10.99.2.0/24" }
$nodes = [ordered]@{ "sw-a" = @("netauto-lldp-ab"); "sw-b" = @("netauto-lldp-ab", "netauto-lldp-bc"); "sw-c" = @("netauto-lldp-bc") }

if ($Action -eq "down") {
    foreach ($n in $nodes.Keys) { docker rm -f "lldp-$n" 2>$null | Out-Null }
    foreach ($n in $nets.Keys) { docker network rm $n 2>$null | Out-Null }
    "LLDP lab removed"; exit 0
}

foreach ($n in $nets.Keys) {
    if (-not (docker network ls --format "{{.Name}}" | Select-String -SimpleMatch -Quiet $n)) {
        docker network create --subnet $nets[$n] $n | Out-Null
    }
    $id = (docker network inspect -f "{{.Id}}" $n).Substring(0, 12)
    docker run --rm --privileged --net=host $img sh -c "echo 16384 > /sys/class/net/br-$id/bridge/group_fwd_mask" | Out-Null
}
foreach ($name in $nodes.Keys) {
    docker rm -f "lldp-$name" 2>$null | Out-Null
    $first, $rest = $nodes[$name]
    docker run -d --name "lldp-$name" --hostname $name --cap-add NET_ADMIN --cap-add NET_RAW `
        --network $first $img sleep infinity | Out-Null
    foreach ($extra in @($rest)) { if ($extra) { docker network connect $extra "lldp-$name" } }
    docker exec "lldp-$name" sh -c "apk add --no-cache -q lldpd >/dev/null && lldpd -I 'eth*'" | Out-Null
}
"LLDP lab up: lldp-sw-a, lldp-sw-b, lldp-sw-c (neighbours appear after ~30 s)"
