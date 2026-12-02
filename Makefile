# Linux/macOS/WSL entry point. Windows users: `python -m tools.tasks <target>` (same targets).
PY ?= python

.PHONY: help setup lint ansible-lint test index docs mermaid lab-up lab-down ci

help:            ## list targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'

setup:           ## install pinned deps (editable) and git hooks
	$(PY) -m tools.tasks setup

lint:            ## ruff, black, mypy, yamllint, mermaid structure, index freshness
	$(PY) -m tools.tasks lint

ansible-lint:    ## ansible-lint the shared roles (native or in Docker)
	$(PY) -m tools.tasks ansible-lint

test:            ## offline pytest suite with coverage gate (>=80%)
	$(PY) -m tools.tasks test

index:           ## regenerate project index tables
	$(PY) -m tools.tasks index

docs:            ## sync project docs and build the MkDocs site (strict)
	$(PY) -m tools.tasks docs

mermaid:         ## render every Mermaid block with mermaid-cli (needs Node.js)
	$(PY) -m tools.tasks mermaid

lab-up:          ## start the mock vendor APIs (docker compose)
	$(PY) -m tools.tasks lab-up

lab-down:        ## stop the mock vendor APIs
	$(PY) -m tools.tasks lab-down

ci: lint test docs  ## what CI runs
