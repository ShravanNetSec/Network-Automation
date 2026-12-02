# P03 lab

- **Firewall:** `docker compose -f shared/lab/compose/mocks.yml up -d --build mock-panos`, then set `PANOS_API_KEY` (see the P02 lab README).
- **Switches (🧪):** `campus-mixed.clab.yml` in WSL2. NAPALM's EOS driver needs eAPI. On each cEOS:
  ```text
  management api http-commands
     no shutdown
  ```
  Credentials: `LAB_USER=admin`, `LAB_PASSWORD=admin` (cEOS default from containerlab).
- **No lab?** The unit tests replay recorded NAPALM output (`tests/fixtures/napalm_eos_leaf1.json`).
