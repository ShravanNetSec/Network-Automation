# P05 - secrets management. `apply` rotates the lab firewall's API key (needs Vault + AppRole env).
PY ?= python
DEVICE ?= pa-lab-01
CHANGE_ID ?=

.PHONY: lab check apply test rollback audit

lab:       ## Vault dev + PAN-OS mock + bootstrap (set VAULT_DEV_ROOT_TOKEN first)
	docker compose -f ../../shared/lab/compose/vault.yml up -d
	docker compose -f ../../shared/lab/compose/mocks.yml up -d --build mock-panos
	VAULT_TOKEN=$$VAULT_DEV_ROOT_TOKEN $(PY) lab/bootstrap_vault.py

check:     ## dry-run rotation
	$(PY) -m p05_secrets rotate --device $(DEVICE)

apply:     ## rotate for real (requires CHANGE_ID)
	@test -n "$(CHANGE_ID)" || (echo "set CHANGE_ID=CHG..." && exit 50)
	$(PY) -m p05_secrets rotate --device $(DEVICE) --apply --change-id $(CHANGE_ID)

audit:     ## report-only secrets-practice audit of the repo
	$(PY) -m p05_secrets audit ../..

test:
	$(PY) -m pytest tests --cov=p05_secrets --cov-fail-under=80

rollback:  ## automatic inside apply; manual: vault kv rollback
	@echo "vault kv rollback -version=<previous> secret/netauto/panos/$(DEVICE)"
