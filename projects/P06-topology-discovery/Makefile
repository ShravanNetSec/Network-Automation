# P06 - topology discovery. Read-only.
PY ?= python
INV ?= inventory/lab.yml
SEED ?= sw-a

.PHONY: lab check apply test rollback

lab:       ## three lldpd containers (Windows: run the .ps1 directly)
	pwsh ../../shared/lab/lldp-docker-lab.ps1 up

check:     ## discover + verify against the intended links
	$(PY) -m p06_topology discover -i $(INV) --seed $(SEED) --expected data/expected-links.yml --out out

apply:     ## alias: read-only
	$(MAKE) check

test:
	$(PY) -m pytest tests --cov=p06_topology --cov-fail-under=80

rollback:
	@echo "Nothing to roll back: P06 is read-only."
