# Cheat sheets

One-page references to keep open while you work. Each one links back to the foundation
chapter that explains the *why*.

| Cheat sheet | For |
|---|---|
| [Ansible](ansible.md) | commands, network connection types, resource-module states, safe-change skeleton |
| [Netmiko](netmiko.md) | SSH/CLI automation, parsing flags, file transfer |
| [Nornir](nornir.md) | inventory, filters, tasks, parallel runs |
| [NAPALM](napalm.md) | multi-vendor getters, config merge/replace/compare/rollback |
| [pan-os-python](pan-os-python.md) | the PAN-OS/Panorama object model, create vs apply, commit/push |
| [PAN-OS XML API](panos-xml-api.md) | keygen, xpaths, config/op/commit/job calls, response codes |
| [Terraform](terraform.md) | plan/apply workflow, pinning, state, network patterns |
| [Jinja2](jinja2.md) | syntax, loop helpers, filters, the library's environment settings |
| [Git](git.md) | the 30 commands network engineers actually need |
| [Regex / TextFSM](regex-textfsm.md) | network regex patterns, TextFSM template syntax |

!!! note "Versions"
    Library APIs shown here match the versions pinned in each project. When a project pins a
    different version, its README notes any differences.
