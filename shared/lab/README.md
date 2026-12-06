# shared/lab

| Path | Contents |
|---|---|
| `mocks/` | `netauto_mocks` FastAPI package (PAN-OS firewall + Panorama, ISE, NSX, ServiceNow), fixtures, tests, Dockerfile |
| `compose/` | `mocks.yml`, `netbox.yml` (+ `netbox.env.example`), `batfish.yml`, `observability.yml` |
| `netlab/` | `netlab` CLI and web portal (`netlab portal`): device catalog, topology canvas, browser consoles, lab profiles, RAM guard, vrnetlab image builder, WSL2 setup scripts ([docs](../../docs/lab-platform.md)) |
| `containerlab/` | `core-frr.clab.yml` (free images), `campus-mixed.clab.yml` (SR Linux + user-supplied cEOS), FRR configs |

Full instructions, including Windows/WSL2 notes and free real-platform labs, are in
[docs/lab.md](../../docs/lab.md). The mock API reference is in
[docs/shared-library.md](../../docs/shared-library.md#mock-apis).
