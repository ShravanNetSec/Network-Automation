# P03 - health report. Read-only: `check` and `apply` both just produce the report.
PY ?= python
INV ?= inventory/lab.yml
OUT ?= reports/out

.PHONY: lab check apply test rollback

lab:       ## PAN-OS mock (cEOS via containerlab: see lab/README.md)
	docker compose -f ../../shared/lab/compose/mocks.yml up -d --build mock-panos

check:     ## produce HTML/XLSX/JSON (exit 0/1/2/3 = OK/WARN/CRIT/UNKNOWN)
	$(PY) -m p03_health_report run -i $(INV) --out $(OUT)

apply:     ## alias: P03 never changes devices
	$(MAKE) check

test:
	$(PY) -m pytest tests --cov=p03_health_report --cov-fail-under=80

rollback:
	@echo "Nothing to roll back: P03 is read-only."
