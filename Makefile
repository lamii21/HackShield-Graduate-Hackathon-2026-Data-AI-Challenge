# Thin alias: every target forwards to tasks.py, which also works on Windows without make.
PY ?= python

TASKS := setup run sample generate eval tune plots quality errors docs test lint format demo report slides all

.PHONY: $(TASKS) freeze help

$(TASKS):
	$(PY) tasks.py $@

# Final test split at code freeze, once (D-16): make freeze SEED=<new seed>
freeze:
	$(PY) tasks.py freeze --seed $(SEED)

help:
	$(PY) tasks.py help
