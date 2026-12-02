# Terraform cheat sheet (network focus)

| Task | Command |
|---|---|
| Init (providers, backend) | `terraform init` · `-upgrade` to bump within constraints |
| Format / validate | `terraform fmt -recursive` · `terraform validate` |
| Plan (the dry-run) | `terraform plan -out=tfplan` |
| Apply exactly that plan | `terraform apply tfplan` |
| Show plan as JSON (for policy checks) | `terraform show -json tfplan > plan.json` |
| Inspect state | `terraform state list` · `terraform state show <addr>` |
| Import existing objects | `import { to = panos_address_object.db01  id = "..." }` block + plan |
| Refactor without destroy | `moved { from = … to = … }` block |
| Target (break-glass only) | `-target=module.x` |
| Lint / security | `tflint` · `checkov -d .` |

## A provider with pinned versions

```hcl
terraform {
  required_version = ">= 1.6"
  required_providers {
    panos = { source = "PaloAltoNetworks/panos", version = "= 1.11.1" }   # pin exactly; check the registry
    aws   = { source = "hashicorp/aws",          version = "= 5.80.0" }
  }
  backend "s3" {                       # remote state with locking
    bucket = "netauto-tfstate"  key = "panorama/dc.tfstate"  region = "eu-west-1"
    dynamodb_table = "tf-locks"  encrypt = true
  }
}
```

## Patterns

- **Data in variables, logic in modules.** `for_each = { for r in var.rules : r.name => r }` creates one resource per intent item, keyed by a stable name (never `count` for things that get reordered).
- **Lifecycle guards** for critical objects: `lifecycle { prevent_destroy = true }`.
- **Firewall rule order:** use the provider's rule-group/position resources (P18 compares this to Ansible). Order is policy.
- **Commit is separate** for PAN-OS: the provider writes the candidate, and a commit step (a provider-specific mechanism or a script) makes it live. Read the provider docs for the version you pin.

## Gotchas

- Plans show `~ update in-place` for every run → a non-normalised value (e.g. `/32` added by the device). Fix the input.
- Two Terraform states (or Terraform + humans) managing the same objects: endless drift.
- State files contain secrets. Encrypt the backend and restrict access.
- `-target` and `-refresh=false` hide problems. Use them only in emergencies.
