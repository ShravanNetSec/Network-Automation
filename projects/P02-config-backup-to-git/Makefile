# P02 - config backup to Git. Read-only towards devices, so there is no `apply`.
PY ?= python
INV ?= inventory/lab.yml
REPO ?= ../../.local/backups-repo
LIMIT ?=

.PHONY: lab check apply test rollback history

lab:       ## start the PAN-OS mock (containerlab nodes: see lab/README.md)
	docker compose -f ../../shared/lab/compose/mocks.yml up -d --build mock-panos

check:     ## run a backup (it IS the safe operation: read-only + local Git commit)
	$(PY) -m p02_config_backup run --inventory $(INV) --repo $(REPO) $(if $(LIMIT),--limit $(LIMIT),) --report reports/out

apply:     ## alias of check: P02 never changes devices
	$(MAKE) check

history:   ## history of one device: make history DEVICE=pa-lab-01 PLATFORM=panos
	$(PY) -m p02_config_backup history --repo $(REPO) --device $(DEVICE) --platform $(or $(PLATFORM),eos)

test:      ## offline tests
	$(PY) -m pytest tests --cov=p02_config_backup --cov-fail-under=80

rollback:  ## P02 has nothing to roll back; backups are inputs to other projects' rollbacks
	@echo "Nothing to roll back: P02 only reads devices. Use git revert in the backup repo to undo a bad commit."
