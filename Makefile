# Thin alias: every target forwards to tasks.py, which also works on Windows without make.
PY ?= python

TASKS := setup run sample generate eval tune plots quality docs test lint format demo report all

.PHONY: $(TASKS) help

$(TASKS):
	$(PY) tasks.py $@

help:
	$(PY) tasks.py help
