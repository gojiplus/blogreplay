.PHONY: ci-docker
ci-docker:
	actionlint .github/workflows/replay.yml
	docker run --rm -v "$(CURDIR):/work:ro" -w /work python:3.13 sh -ec '\
	  pip install -q -r requirements.txt black isort flake8 pytest && \
	  black --check *.py tests && isort --profile black --check-only *.py tests && \
	  flake8 *.py tests && python -m pytest -p no:cacheprovider -q'
