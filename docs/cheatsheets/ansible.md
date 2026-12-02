# Ansible cheat sheet

## Commands

| Task | Command |
|---|---|
| Dry run with diff | `ansible-playbook site.yml --check --diff` |
| Apply (library convention) | `ansible-playbook site.yml -e apply=true` |
| Limit hosts | `--limit 'fw-dc-*'` · `--limit @retry.txt` |
| Syntax check | `ansible-playbook site.yml --syntax-check` |
| List what would run | `--list-hosts` · `--list-tasks` · `--list-tags` |
| Step / start at | `--step` · `--start-at-task "Backup \| save config"` |
| Ad hoc | `ansible eos -m arista.eos.eos_command -a "commands='show version'"` |
| Inventory view | `ansible-inventory -i inventory/ --graph` · `--host leaf1` |
| Collections | `ansible-galaxy collection install -r requirements.yml -p collections` |
| Docs | `ansible-doc paloaltonetworks.panos.panos_security_rule` |
| Lint | `ansible-lint playbooks/ roles/` |
| Vault | `ansible-vault create/edit/view/encrypt_string` · `--vault-id lab@prompt` |

## Connection types for network gear

| `ansible_connection` | Use for | `ansible_network_os` |
|---|---|---|
| `ansible.netcommon.network_cli` | SSH CLI (IOS, NX-OS, EOS, ASA, Junos CLI) | `cisco.ios.ios`, `arista.eos.eos`, `cisco.asa.asa`… |
| `ansible.netcommon.netconf` | NETCONF (Junos, IOS-XE, NX-OS) | `junipernetworks.junos.junos`… |
| `ansible.netcommon.httpapi` | REST/eAPI/NX-API, FortiOS | `arista.eos.eos`, `fortinet.fortios.fortios` |
| `ansible.builtin.local` | API-driven modules that connect themselves (PAN-OS `provider:`, ISE, NSX) | — |

## Resource-module states

`merged` (add/update) · `replaced` (per item) · `overridden` (whole resource, deletes extras ⚠) ·
`deleted` ⚠ · `gathered` (read into structured data) · `rendered` (offline: data → CLI) ·
`parsed` (offline: CLI text → data). See [chapter 8](../00-foundations/08-idempotency-drift.md).

## Playbook skeleton (the library's safe-change pattern)

```yaml
- name: Change
  hosts: eos
  gather_facts: false
  serial: "{{ batch_size | default(1) }}"      # canary first
  max_fail_percentage: 0
  tasks:
    - block:
        - ansible.builtin.include_role: {name: precheck}
        - ansible.builtin.include_role: {name: backup}
        - name: Change
          arista.eos.eos_vlans:
            config: "{{ vlans }}"
            state: merged
          check_mode: "{{ not (apply | default(false) | bool) }}"
        - ansible.builtin.include_role: {name: postcheck}
      rescue:
        - ansible.builtin.include_role: {name: rollback}
        - ansible.builtin.fail: {msg: rolled back}
```

## Variable precedence (the bits that matter)

`-e extra vars` (highest) > task vars > `include_role vars` > play vars > host_vars >
group_vars (child > parent > all) > role defaults (lowest). Put tunables in
`roles/x/defaults/main.yml` and environment data in `group_vars/`.

## Keywords you'll use

`register`, `when`, `loop` + `loop_control: {label: …}`, `changed_when`, `failed_when`,
`check_mode`, `delegate_to: localhost`, `run_once`, `no_log: true`, `tags`, `notify`/handlers,
`block`/`rescue`/`always`, `until`/`retries`/`delay` (polling).

## Gotchas

- Quote values that start with `{{`. Use FQCNs (`ansible.builtin.copy`).
- `cli_command` always reports `changed`. Set `changed_when: false` for reads.
- Read tasks need `check_mode: false` or they're skipped in `--check`.
- Network modules run on the control node. `delegate_to: localhost` for file writes.
- Ansible doesn't run natively on Windows: use WSL2.
