PYTHON ?= python3
SERVICE_PORT ?= 8080
DEMO_PORT ?= 8777

.PHONY: test eval bench demo serve

test:
	KAIROS_OFFLINE=1 $(PYTHON) -m unittest discover tests

eval:
	KAIROS_OFFLINE=1 $(PYTHON) starter_kit/evaluate.py --agent agent.py --data starter_kit/dev.jsonl

bench:
	$(PYTHON) tools/bench.py

demo:
	KAIROS_OFFLINE=1 $(PYTHON) demo/server.py --port $(DEMO_PORT)

serve:
	$(PYTHON) -m kairos.service --port $(SERVICE_PORT)
