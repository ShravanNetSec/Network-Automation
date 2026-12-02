# Nornir cheat sheet

Nornir = inventory + parallel task runner in pure Python. Think "Ansible's execution model,
but your tasks are Python functions".

```python
from nornir import InitNornir
from nornir.core.filter import F
from nornir.core.task import Result, Task
from nornir_netmiko.tasks import netmiko_send_command
from nornir_utils.plugins.functions import print_result

nr = InitNornir(
    runner={"plugin": "threaded", "options": {"num_workers": 20}},
    inventory={"plugin": "SimpleInventory",
               "options": {"host_file": "inventory/hosts.yml", "group_file": "inventory/groups.yml"}},
)
eos = nr.filter(F(platform="eos") & F(data__site="lab-dc1"))     # advanced filter

def facts(task: Task) -> Result:
    out = task.run(netmiko_send_command, command_string="show version", use_textfsm=True)
    return Result(host=task.host, result=out.result[0]["version"])

res = eos.run(task=facts, name="collect versions")
print_result(res)
failed = res.failed_hosts            # dict of host -> MultiResult
```

| Concept | Notes |
|---|---|
| Inventory | `hosts.yml` / `groups.yml` / `defaults.yml`; plugins for NetBox (`nornir_netbox`) and Ansible |
| `F()` filters | `F(groups__contains="core")`, `~F(...)` negation, `&` / `\|` combine |
| Task | a function taking `task: Task` and returning `Result`; nest with `task.run()` |
| Plugins | `nornir_netmiko`, `nornir_napalm`, `nornir_scrapli`, `nornir_jinja2`, `nornir_utils` |
| Credentials | set `nr.inventory.defaults.username/password` from `get_secret()` at runtime, never in YAML |
| Dry run | built in: `InitNornir(dry_run=True)`, and tasks check `task.is_dry_run()` |

## Gotchas

- A failed host is skipped by later `run()` calls until you `nr.data.reset_failed_hosts()`.
- `num_workers` is your blast radius for parallel *connections*. Keep changes serial (or behind ChangeRunner).
- Exceptions inside tasks are captured into `Result.exception`, so check `res.failed`.
