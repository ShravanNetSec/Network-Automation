# Decision guides

"Which tool when?" Short matrices with a recommendation, not a survey. Each one ends with
the projects where that decision is made in practice.

| Guide | Question |
|---|---|
| [Automation tool](tool-selection.md) | Ansible vs Python vs Nornir vs Terraform vs vendor SDK |
| [Device connection library](connection-libraries.md) | Netmiko vs Scrapli vs NAPALM vs ncclient vs pygnmi vs vendor API |
| [Output parser](parsers.md) | TextFSM vs TTP vs Genie vs structured output |
| [Firewall automation path](firewall-automation.md) | PAN-OS: XML API vs REST vs pan-os-python vs Ansible vs Terraform; Panorama vs direct |
| [Where it runs](orchestration.md) | cron vs CI pipeline vs AWX vs Event-Driven Ansible vs a portal |
| [When not to automate](when-not-to-automate.md) | the honest counter-guide |
| [Dependency policy](dependency-policy.md) | how this library pins and upgrades |
