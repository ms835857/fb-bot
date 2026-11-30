.PHONY: test rune-smoke eval

PYTHON ?= $(shell if [ -x "$(CURDIR)/.venv/bin/python" ]; then echo "$(CURDIR)/.venv/bin/python"; else command -v python3; fi)

test:
	@if "$(PYTHON)" -c 'import pytest' >/dev/null 2>&1; then \
	  cd /tmp && PYTHONPATH="$(CURDIR)" PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" -m pytest -q -p no:cacheprovider "$(CURDIR)/tests"; \
	else \
	  cd /tmp && PYTHONPATH="$(CURDIR)" PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" -m unittest discover -s "$(CURDIR)/tests" -v; \
	fi

rune-smoke:
	cd /tmp && PYTHONPATH="$(CURDIR)" PYTHONDONTWRITEBYTECODE=1 "$(PYTHON)" "$(CURDIR)/desktop-rune/tests/smoke.py"

eval:
	npx --yes promptfoo@latest eval -c promptfoo.yaml
