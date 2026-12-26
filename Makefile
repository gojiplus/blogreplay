.PHONY: ci-docker
ci-docker:
	actionlint .github/workflows/*.yml
	docker run --rm -v "$(CURDIR):/work:ro" -w /work python:3.13 sh -ec '\
	  pip install -q -r requirements.txt -r history/requirements.txt black isort flake8 pytest && \
	  black --check *.py tests history && isort --profile black --check-only *.py tests history && \
	  flake8 *.py tests history && python -m pytest -p no:cacheprovider -q'
