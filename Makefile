PY ?= .venv/bin/python
UV ?= uv

.PHONY: setup smoke smoke-live smoke-offline test check lint js-check package package-check run

setup:
	$(UV) sync --frozen --extra dev

smoke: smoke-offline

smoke-live:
	$(PY) -m pytest -m network

# Szybka wersja bez sieci.
smoke-offline:
	$(PY) -m pytest -m "not network"

test: smoke-offline

check: lint js-check

lint:
	.venv/bin/ruff check tui fanfilm_tui.py scripts tests plugin.video/plugin.video.fanfilm/lib/ff plugin.video/plugin.video.fanfilm/lib/native plugin.video/plugin.video.fanfilm/lib/resolvers plugin.video/plugin.video.fanfilm/lib/api plugin.video/plugin.video.fanfilm/lib/sources plugin.video/plugin.video.fanfilm/const.py plugin.video/plugin.video.fanfilm/cdefs.py

js-check:
	node --check plugin.video/plugin.video.fanfilm/web/mod/fanfilm.user.js
	node --check repository.fanfilm-main/fanfilm.user.js

package:
	$(PY) -m build --no-isolation

package-check: package
	$(PY) scripts/check_package.py

run:
	./run_tui.sh
