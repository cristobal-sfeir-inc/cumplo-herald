-include .env
export

.PHONY: lint
lint:
	@poetry run ruff check --no-fix .
	@poetry run ruff format --check .
	@poetry run basedpyright
	@poetry run docformatter --check --recursive cumplo_herald

.PHONY: format
format:
	@poetry run ruff format .
	@poetry run ruff check --fix .
	@poetry run docformatter --in-place --recursive cumplo_herald

build:
	@CUMPLO_PYPI_TOKEN=$$(gcloud auth print-access-token) docker compose build cumplo-herald

start:
	@docker-compose up -d cumplo-herald

down:
	@docker-compose down

.PHONY: login
login:
	@gcloud config configurations activate $(PROJECT_ID)
	@gcloud auth application-default login

.PHONY: update-common
update-common:
	@rm -rf .venv
	@poetry cache clear --no-interaction --all cumplo-pypi
	@poetry update
