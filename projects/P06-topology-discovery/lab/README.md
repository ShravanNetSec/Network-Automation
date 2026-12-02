# P06 lab

```powershell
.\shared\lab\lldp-docker-lab.ps1 up         # lldp-sw-a / -b / -c running lldpd
docker exec lldp-sw-b lldpcli show neighbors summary
.\shared\lab\lldp-docker-lab.ps1 down
```

The script sets `group_fwd_mask` on the two lab bridges so LLDP frames pass. See README section 10.
For network-OS LLDP (cEOS, SR Linux), use `shared/lab/containerlab/campus-mixed.clab.yml` in WSL2:
containerlab wires nodes with veth pairs, so LLDP works without any bridge tricks.
