# Test, seed and live targets for microsoft-entra-id-v2.
#   make test                                  offline pytest with a coverage gate (no tenant)
#   make seed INSTANCE=<alias>                 idempotent: resolves the scratch user, alert, named location
#   make live INSTANCE=<alias>                 live run on one box (instance is required)
# Credentials for the app registration load from an envrun file (never printed):
#   make live INSTANCE=<alias> LIVE_ENV=~/path/to/.env.m365
# Setup: see README "Setting up a test environment".

VENV ?= .venv
PY ?= python3
PYTHON := $(VENV)/bin/python
PYFSR ?= pyfsr
COV_MIN ?= 80
INSTANCE ?=
LIVE_ENV ?=
ENTRA_SCRATCH_PREFIX_B ?=
ENTRA_PROTECTED_PREFIXES ?=
ENTRA_CONFIG ?= M365 Lab

ENVRUN := $(if $(LIVE_ENV),envrun $(LIVE_ENV) --,)

.PHONY: setup test seed live

setup: $(VENV)/.installed

$(VENV)/.installed: requirements-dev.txt
	$(PY) -m venv $(VENV)
	$(VENV)/bin/pip install -q -r requirements-dev.txt pytest-cov $(PYFSR)
	@touch $@

test: setup
	$(PYTHON) -m pytest -q --cov=. --cov-config=.coveragerc --cov-report=term --cov-fail-under=$(COV_MIN)

seed: setup
	@test -n "$(INSTANCE)" || { echo "usage: make seed INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(ENVRUN) env PYFSR_INSTANCE=$(INSTANCE) ENTRA_SCRATCH_PREFIX_B="$(ENTRA_SCRATCH_PREFIX_B)" \
		ENTRA_PROTECTED_PREFIXES="$(ENTRA_PROTECTED_PREFIXES)" ENTRA_CONFIG="$(ENTRA_CONFIG)" \
		$(PYTHON) tools/seed_entra.py --instance $(INSTANCE)

live: setup
	@test -n "$(INSTANCE)" || { echo "usage: make live INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(ENVRUN) env ENTRA_CONFIG="$(ENTRA_CONFIG)" $(PYTHON) -m pyfsr.connector_live --instance $(INSTANCE)
