# Jinja2 cheat sheet

Deep dive: [chapter 6](../00-foundations/06-jinja2.md).

| Syntax | Example |
|---|---|
| Output | `{{ hostname }}` · `{{ intf.description \| default('unused') }}` |
| Loop | `{% for v in vlans %}vlan {{ v.id }}{% endfor %}` |
| Loop helpers | `loop.index` (1-based), `loop.index0`, `loop.first`, `loop.last`, `loop.length` |
| Conditional | `{% if i.mode == 'trunk' %}…{% elif %}…{% else %}…{% endif %}` |
| Tests | `is defined`, `is none`, `is string`, `is number`, `in` |
| Set | `{% set mgmt = interfaces \| selectattr('mgmt') \| first %}` |
| Macro | `{% macro acl(r) %}{{ r.seq }} {{ r.action }}{% endmacro %}` |
| Import | `{% import 'macros.j2' as m %}{{ m.managed_banner('intent.yml') }}` |
| Include | `{% include 'snippets/ntp.j2' %}` |
| Whitespace | `{%- … -%}` trims; prefer `trim_blocks` + `lstrip_blocks` |
| Comment | `{# not rendered #}` |
| Raw | `{% raw %}{{ not a variable }}{% endraw %}` |

## Filters worth knowing

| Filter | Example → result |
|---|---|
| `default` | `{{ x \| default('n/a') }}` · `default(omit)` (Ansible) |
| `join` | `{{ [10,20] \| join(',') }}` → `10,20` |
| `sort` | `{{ vlans \| sort(attribute='id') }}` |
| `selectattr` / `rejectattr` | `{{ intfs \| selectattr('enabled') \| list }}` |
| `map` | `{{ peers \| map(attribute='ip') \| list }}` |
| `unique`, `min`, `max`, `length` | |
| `upper`, `lower`, `replace`, `truncate`, `indent` | |
| `e` / `escape` | XML/HTML escaping |
| `tojson` / `to_nice_yaml` (Ansible) | serialisation |
| `ansible.utils.ipaddr('network')` etc. | IP math in Ansible templates |

## Python setup used in the library

```python
env = Environment(loader=FileSystemLoader("templates"), undefined=StrictUndefined,
                  trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True)
text = env.get_template("eos/vlans.j2").render(**data)
```
