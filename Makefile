PY := .venv/bin/python

.PHONY: smoke smoke-offline test run

# Pełna siatka bezpieczeństwa (z testami sieciowymi) — bramka każdego etapu refaktoru.
smoke:
	$(PY) -m pytest

# Szybka wersja bez sieci.
smoke-offline:
	$(PY) -m pytest -m "not network"

test: smoke

run:
	./run_tui.sh
