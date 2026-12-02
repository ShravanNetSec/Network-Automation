# P01 - NetBox source of truth. Dry-run is the default; `apply` needs CHANGE_ID.
PY ?= python
SEED ?= data/lab-seed.yml
CHANGE_ID ?=

.PHONY: lab check apply test rollback inventory orphans

lab:        ## start the lab NetBox (from the repo root compose file)
	$(PY) ../../shared/lab/compose/make_netbox_env.py || true
	docker compose -f ../../shared/lab/compose/netbox.yml up -d

check:      ## validate the seed, then dry-run the sync (exit 2 = changes pending)
	$(PY) -m p01_netbox_sot validate --seed $(SEED)
	$(PY) -m p01_netbox_sot plan --seed $(SEED)

apply:      ## apply the seed to NetBox (requires CHANGE_ID=...)
	@test -n "$(CHANGE_ID)" || (echo "set CHANGE_ID=CHG..." && exit 50)
	$(PY) -m p01_netbox_sot apply --seed $(SEED) --change-id $(CHANGE_ID)

orphans:    ## report managed objects that are no longer in the seed (never deletes)
	$(PY) -m p01_netbox_sot orphans --seed $(SEED)

inventory:  ## export inventories from NetBox
	$(PY) -m p01_netbox_sot inventory --format ansible --out inventory/from-netbox.yml
	$(PY) -m p01_netbox_sot inventory --format netauto --overrides inventory/lab-overrides.yml --out inventory/netauto.yml

test:       ## offline tests (+ live NetBox tests when NETBOX_URL/NETBOX_TOKEN are set)
	$(PY) -m pytest tests --cov=p01_netbox_sot --cov-fail-under=80

rollback:   ## automatic on failure; manual = re-apply the previous seed from Git
	@echo "Rollback is automatic inside 'apply'. For a manual rollback:"
	@echo "  git checkout <previous-commit> -- $(SEED) && make apply CHANGE_ID=..."
