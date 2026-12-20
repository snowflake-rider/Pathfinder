PY := .venv/bin/python
BUN ?= $(HOME)/.bun/bin/bun
PORT ?= 8766
SCENARIO ?= clear
COMPOSE := docker compose -f recorder/compose.yml

.PHONY: proto verify verify-nav verify-mac replay services-up services-down

proto:
	protoc --proto_path=proto --python_out=src/topst_nav/proto proto/crosswalk.proto
	protoc-c --proto_path=proto --c_out=nats/gen proto/crosswalk.proto

verify: verify-nav verify-mac

verify-nav:
	uv run pytest -q tests --ignore=tests/recorder --ignore=tests/server --ignore=tests/ui
	$(MAKE) -C boards/aig test
	uv run python -I .claude/skills/prove-nav-gate/model/check.py --impl impl_core --mutants

verify-mac: services-up
	$(MAKE) -C nats test
	$(BUN) test tests/recorder tests/server tests/ui

replay:
	$(PY) -I -m topst_nav replay --port $(PORT) --scenario $(SCENARIO) $(ARGS)

services-up:
	$(COMPOSE) up -d --wait

services-down:
	$(COMPOSE) down
