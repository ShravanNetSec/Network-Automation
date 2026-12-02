# P04 - bulk read-only command runner.
PY ?= python
INV ?= inventory/lab.yml
CMDS ?= data/commands.yml
LIMIT ?=

.PHONY: lab check apply test rollback

lab:       ## two FRR routers with eBGP (Windows: run the .ps1 directly)
	pwsh ../../shared/lab/containerlab/frr-docker-lab.ps1 up

check:     ## validate every command in the command set against the guard (no device contact)
	$(PY) -c "from p04_bulk_runner.runner import load_commands; load_commands('$(CMDS)'); print('command set OK')"

apply:     ## run the command set (read-only)
	$(PY) -m p04_bulk_runner run -i $(INV) --commands $(CMDS) $(if $(LIMIT),--limit $(LIMIT),) --out out

test:
	$(PY) -m pytest tests --cov=p04_bulk_runner --cov-fail-under=80

rollback:
	@echo "Nothing to roll back: P04 only runs guarded read-only commands."
