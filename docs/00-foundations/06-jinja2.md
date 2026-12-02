# 6. Jinja2 templating deep dive

## Concept

Jinja2 turns **data + template → text**. For networks the text is CLI config, PAN-OS XML
elements, or Markdown/HTML reports. It's the "render" step of chapter 5.

```mermaid
flowchart LR
    y[(intent YAML)]:::ext --> v[validate<br/>pydantic]:::ro --> r[render<br/>Jinja2]:::ro --> c[config text]:::ro
    t[templates/*.j2]:::ext --> r
    c --> d{diff vs device}:::ro
    d -->|changes| push[push, apply only]:::change
    classDef ro fill:#d1f0d8,stroke:#1a7f37,color:#0b3d1a
    classDef change fill:#ffe2c2,stroke:#bc4c00,color:#4a1d00
    classDef ext fill:#d6e6ff,stroke:#0969da,color:#0a2a5c
```

### The syntax you'll use 95 % of the time

| Syntax | Meaning |
|---|---|
| `{{ var }}` | output a value |
| `{% for x in list %}…{% endfor %}` | loop (`loop.index`, `loop.first`, `loop.last` available) |
| `{% if cond %}…{% elif %}…{% else %}…{% endif %}` | condition |
| `{{ x \| filter(arg) }}` | filters: `default`, `join`, `upper`, `sort(attribute=…)`, `selectattr`, `map`, `unique`, `ipaddr` (Ansible) |
| `{% set y = … %}` | local variable (scoped to the block) |
| `{% macro name(args) %}…{% endmacro %}` | reusable snippet (see `shared/templates/macros.j2`) |
| `{% include 'x.j2' %}` / `{% import 'macros.j2' as m %}` | composition |
| `{#- comment -#}` | comment; `-` trims adjacent whitespace |

### Whitespace control

Network configs are whitespace-sensitive and diffed line by line, so blank lines from
`{% if %}` tags cause noisy diffs. Set `trim_blocks=True` and `lstrip_blocks=True`
(as below and in `netauto_common.reporting`) and you'll rarely need manual `{%-`.

## Example: an EOS-style config from YAML

```python
--8<-- "ex06_jinja.py"
```

Output:

```text
hostname leaf1
!
vlan 10
   name USERS
vlan 20
   name VOICE
vlan 99
   name QUARANTINE
   state suspend
!
interface Ethernet1
   description uplink core1
   switchport mode trunk
   switchport trunk allowed vlan 10,20
interface Ethernet2
   description desk-101
   switchport access vlan 10
! StrictUndefined caught: 'hostnmae' is undefined
```

### Rules this library follows

1. **`StrictUndefined` always.** The default Jinja2 behaviour renders a missing variable as an *empty string*, so `ip address {{ ip }} {{ mask }}` silently becomes `ip address  ` on the device.
2. **No logic in templates that belongs in data.** If you're computing subnets in Jinja, do it in Python (or a validated model) and pass the result in.
3. **One template per platform per feature** (`templates/eos/vlans.j2`, `templates/ios/vlans.j2`), with a shared data model. That's how P29 renders one intent to four vendors.
4. **Escape when rendering XML.** Use `| e` or the shared macros. A description containing `&` breaks a PAN-OS `set`.
5. **Autoescape on for HTML reports**, off for CLI. Device output pasted into an HTML report must never become markup.
6. **Test templates.** Render with fixture data and assert on the output (see `shared/python/tests/test_shared_templates.py`).

### Ansible specifics

- Ansible templates are Jinja2 with extra filters (`ansible.utils.ipaddr`, `to_nice_yaml`, `combine`) and lookups.
- Inside a playbook, `"{{ var }}"` **must be quoted** when a YAML value starts with `{{`.
- `ansible.builtin.template` renders a file. Network `*_config` modules accept `src: template.j2` directly.

## Common mistakes

- Forgetting `StrictUndefined` and pushing half-empty commands.
- Unquoted Jinja in YAML (`value: {{ x }}` is a YAML parse error).
- Huge `{% if platform == ... %}` trees in one template. Split per platform instead.
- Sorting nothing: if the data order changes, the rendered order changes, and every diff shows churn. Sort lists you render (`| sort(attribute='id')`) unless order is meaningful (firewall rules!).
- Rendering firewall rules with `sort`. Rule **order is policy**, so never sort rulebases.

## Used by

P08, P11, P14, P24, P29, P35, P45. Reports in every project use `netauto_common.reporting`.
