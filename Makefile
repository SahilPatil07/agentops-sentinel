PYTHON ?= python

.PHONY: test evaluate up demo down
test:
	$(PYTHON) -m pytest -q

evaluate:
	$(PYTHON) -m evals.evaluate

up:
	docker compose up --build --wait

demo:
	pwsh -NoProfile -File scripts/demo.ps1

down:
	docker compose down
