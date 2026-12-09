PY ?= python
export PYTHONPATH := src

.PHONY: setup run sample generate eval tune plots quality errors docs freeze test demo lint all

setup:            ## install dependencies
	$(PY) -m pip install -r requirements.txt

run:              ## process the 4 synthetic claims -> results/
	$(PY) -m vericlaim --all

sample:           ## process data/sample-claim
	$(PY) -m vericlaim --sample

generate:         ## seeded dev/test splits -> data/generated/ (gitignored)
	$(PY) -m vericlaim.eval.generator

eval:             ## official cases + perturbations + dev/test splits -> results/metrics.json, results/plots/
	$(PY) -m vericlaim.eval.evaluate

tune:             ## threshold sweep on the dev split only -> results/tuning.json
	$(PY) -m vericlaim.eval.tune

plots:            ## redraw results/plots/ from the saved results
	$(PY) -m vericlaim.eval.plots

quality:          ## data-quality report -> results/data_quality.md (also run by make eval)
	$(PY) -m vericlaim.eval.data_quality

errors:           ## error examples of the test split, with traces -> results/error_examples.md
	$(PY) -m vericlaim.eval.error_analysis

docs:             ## render docs/ and report/sections/ from results/ (also run by make eval)
	$(PY) -m vericlaim.eval.render

freeze:           ## final test split at code freeze, once: make freeze SEED=<new seed> (D-16)
	$(PY) -m vericlaim.eval.freeze --seed $(SEED)

test:             ## automated tests
	$(PY) -m pytest -q

demo:             ## Streamlit demo
	streamlit run app/streamlit_app.py

lint:
	ruff check src tests app

all: setup test eval
