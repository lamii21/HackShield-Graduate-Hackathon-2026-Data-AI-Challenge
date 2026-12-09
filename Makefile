PY ?= python
export PYTHONPATH := src

.PHONY: setup run sample eval test demo lint all

setup:            ## install dependencies
	$(PY) -m pip install -r requirements.txt

run:              ## process the 4 synthetic claims -> results/
	$(PY) -m vericlaim --all

sample:           ## process data/sample-claim
	$(PY) -m vericlaim --sample

eval:             ## official cases + perturbations -> results/metrics.json
	$(PY) -m vericlaim.eval.evaluate

test:             ## automated tests
	$(PY) -m pytest -q

demo:             ## Streamlit demo
	streamlit run app/streamlit_app.py

lint:
	ruff check src tests app

all: setup test eval
