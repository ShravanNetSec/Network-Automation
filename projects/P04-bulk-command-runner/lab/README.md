# P04 lab

```powershell
.\shared\lab\containerlab\frr-docker-lab.ps1 up    # clab-core-r1 / clab-core-r2, eBGP up in ~20 s
docker exec clab-core-r1 vtysh -c "show ip bgp summary"
.\shared\lab\containerlab\frr-docker-lab.ps1 down
```

This needs only Docker (no containerlab, works on Windows). For SSH platforms (cEOS), use
`shared/lab/containerlab/campus-mixed.clab.yml` in WSL2.
