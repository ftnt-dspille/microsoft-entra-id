# Test, seed and live targets for microsoft-entra-id-v2.
#   make test                                  offline pytest with a coverage gate (no tenant)
#   make seed INSTANCE=<alias>                 idempotent: resolves the scratch user, alert, named location
#   make live INSTANCE=<alias>                 live run on one box (instance is required)
# Credentials for the app registration load from an envrun file (never printed):
#   make live INSTANCE=<alias> LIVE_ENV=~/path/to/.env.m365
# Data Ingestion Wizard (scheduled): the collection is generated, compiled, set up disabled, and proven live.
#   make ingestion-spec                        regenerate playbooks/ingestion.yaml (needs the framework; see README)
#   make ingestion-setup INSTANCE=<alias>      idempotent: the wizard, schedule disabled
#   make ingestion INSTANCE=<alias>            live C1 to C4 (never enables the schedule)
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

FSR_FW_PY ?= $(HOME)/PycharmProjects/fsr-playbook-framework/.venv/bin/python
FSR_FW_SRC ?=
PYFSR_SRC ?=

.PHONY: setup test seed live ingestion-spec ingestion-setup ingestion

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
	$(ENVRUN) env ENTRA_CONFIG="$(ENTRA_CONFIG)" $(PYTHON) tools/run_live.py --instance $(INSTANCE)

ingestion-spec:
	@test -n "$(FSR_FW_SRC)" -a -n "$(PYFSR_SRC)" || { echo "usage: make ingestion-spec FSR_FW_SRC=<fsr-playbook-framework checkout> PYFSR_SRC=<pyfsr src>" >&2; exit 2; }
	PYTHONPATH=$(FSR_FW_SRC):$(PYFSR_SRC) $(FSR_FW_PY) playbooks/ingestion_spec.py

ingestion-setup: setup
	@test -n "$(INSTANCE)" || { echo "usage: make ingestion-setup INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(ENVRUN) env PYFSR_INSTANCE=$(INSTANCE) ENTRA_CONFIG="$(ENTRA_CONFIG)" $(PYTHON) tools/ingestion_setup.py

ingestion: setup
	@test -n "$(INSTANCE)" || { echo "usage: make ingestion INSTANCE=<pyfsr-alias>" >&2; exit 2; }
	$(ENVRUN) env PYFSR_INSTANCE=$(INSTANCE) ENTRA_CONFIG="$(ENTRA_CONFIG)" $(PYTHON) tools/live_ingestion.py $(LIVE_FLAGS)
