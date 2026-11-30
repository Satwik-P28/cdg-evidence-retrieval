# R237 review artifact.
#
#   make smoke           build the C extensions from source, run the tests, audit the claims
#   make audit           fail-closed audit + frozen cohort/receipt verification
#   make reproduce-small Flask documentation cohort, fresh clone at the pinned commit
#   make reproduce-all   all six executable cohorts; exits nonzero for the unavailable AP cohort
#   make baselines       native Git pack control (already part of the cohort runs) + scope matrix
#   make tables          CSV/LaTeX tables generated from raw result JSON
#   make reviewer-archive  sanitized reviewer tarball (no .git, no identity, no remote URLs)
#   make docker-build    container build (requires a Docker daemon; see artifact/README.md)
#
# Audit and smoke make no network calls once dependencies are installed.

ART    := $(abspath $(dir $(lastword $(MAKEFILE_LIST))))
ROOT   := $(abspath $(ART)/..)
PY     ?= $(ROOT)/.venv/bin/python
EXT    := $(ROOT)/artifact/build/cdgfts.so
BPEXT  := $(ROOT)/artifact/build/cdgbp.so
CORPORA ?= $(ROOT)/corpora
EVID   := $(ROOT)/validation/evidence

export CDG_FTS_EXTENSION := $(EXT)
export PYTHONPATH := $(ROOT)/experiments/round-206:$(ROOT)/experiments/round-159:$(ROOT)/experiments/round-153:$(ROOT)/experiments/round-151:$(ROOT)/experiments/round-147:$(ROOT)/experiments/round-137:$(ROOT)/experiments/round-132:$(ROOT)/experiments/round-131:$(ROOT)/experiments/round-120:$(ROOT)/experiments/round-119:$(ROOT)/experiments/round-117

.PHONY: all smoke audit extensions test reproduce-small reproduce-all baselines tables reviewer-archive docker-build clean

all: smoke

extensions:
	bash $(ART)/scripts/build_extensions.sh

test: extensions
	$(PY) -m pytest -q $(ROOT)/experiments/round-206/tests

audit: extensions
	mkdir -p $(EVID)/audit
	$(PY) $(ROOT)/experiments/round-206/audit.py --out $(EVID)/audit/FINAL_RESULTS.json
	$(PY) $(ROOT)/validation/verify_evidence.py

smoke: extensions test audit
	@echo "SMOKE_OK"

reproduce-small: extensions
	@test -d $(CORPORA)/flask || { echo "missing $(CORPORA)/flask; see artifact/DATA_ACQUISITION.md"; exit 2; }
	$(PY) $(ROOT)/validation/run_record.py --id "R237-flask-$$(date -u +%Y%m%dT%H%M%SZ)" \
	  --result $(EVID)/flask.json -- \
	  $(PY) $(ROOT)/experiments/round-206/corpus.py --root $(CORPORA)/flask --corpus flaskdocs \
	  --extension $(EXT) --out $(EVID)/flask.json

reproduce-all: extensions
	bash $(ART)/scripts/reproduce_all.sh

baselines: extensions
	$(PY) $(ROOT)/validation/scope_matrix.py --print
	@echo "Native Git pack arms are measured inside the cohort runs (make reproduce-all)."

tables:
	mkdir -p $(ROOT)/validation/tables
	$(PY) $(ROOT)/validation/tables.py

reviewer-archive:
	bash $(ART)/scripts/make_reviewer_archive.sh

docker-build:
	bash $(ART)/scripts/docker_build.sh

clean:
	rm -rf $(ART)/build $(EVID)/audit
