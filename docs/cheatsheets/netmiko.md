# Netmiko cheat sheet

Netmiko = SSH to network CLIs with prompt handling, paging, enable mode and config mode done for you.

```python
from netmiko import ConnectHandler
from netauto_common.labguard import assert_lab_target
from netauto_common.secrets import get_secret

host = "172.20.20.11"
assert_lab_target(host)
dev = {
    "device_type": "arista_eos",            # cisco_ios, cisco_xe, cisco_nxos, cisco_asa, paloalto_panos,
    "host": host,                           # juniper_junos, fortinet, linux ...
    "username": get_secret("LAB_USER").reveal(),
    "password": get_secret("LAB_PASSWORD").reveal(),
    "secret": "",                           # enable secret if needed
    "fast_cli": False,
    "read_timeout_override": 60,
}
with ConnectHandler(**dev) as conn:          # context manager = always disconnects
    conn.enable()                            # if needed
    out = conn.send_command("show version")
    rows = conn.send_command("show ip interface brief", use_textfsm=True)   # list[dict]
    cfg = conn.send_config_set(["vlan 100", "name netauto"])               # enters/exits config mode
    conn.save_config()
```

| Method | Use |
|---|---|
| `send_command(cmd, read_timeout=…, expect_string=r"…")` | one show command; waits for the prompt |
| `send_command(…, use_textfsm=True / use_ttp=True / use_genie=True)` | parsed output |
| `send_command_timing(cmd)` | prompt-less/interactive commands (wait for quiet) |
| `send_multiline([...])` | interactive dialogs (confirmations) |
| `send_config_set(list)` / `send_config_from_file(path)` | config mode changes |
| `commit()` | Junos / IOS-XR / PAN-OS CLI commit |
| `save_config()` | `write mem` / `copy run start` equivalent |
| `file_transfer(conn, source_file=…, dest_file=…)` | SCP (images, configs) |

## Gotchas

- `ReadTimeout` on long commands: raise `read_timeout` per command, don't globally set huge timeouts.
- Wrong `device_type` gives prompt mismatches. Use `SSHDetect` to autodetect in discovery (P06).
- ASA: `send_command("show run")` needs enable mode, and `terminal pager 0` is handled automatically.
- PAN-OS CLI via Netmiko works, but prefer the XML API (chapter 4).
- Threads: one connection per device per thread. Use Nornir for parallelism.
- Use `session_log="logs/dev.log"` to debug. It records *everything*, including secrets typed, so treat it as sensitive.
