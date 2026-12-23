DC_ENV ?= dev
ENV_FILE ?= $(HOME)/secrets/terraso-backend/.env
ifneq (,$(wildcard $(ENV_FILE)))
	include $(ENV_FILE)
endif
# Extra compose files, threaded through DC_FILE_ARG so they apply to
# run/test/bash/lint alike. Override directly, e.g.:
#   make run DC_EXTRA_FILES="-f docker-compose.local-soilid.yml"
DC_EXTRA_FILES ?=
# Soil ID database: include the soil-id-db container by default. Set to
# "false" to skip it entirely (saves ~2 GB download, faster startup).
# US soil matching still works; only global (HWSD) lookups need it.
SOIL_ID_DATABASE_ENABLED ?= true
ifeq ($(SOIL_ID_DATABASE_ENABLED),true)
	DC_EXTRA_FILES += -f docker-compose.soilid.yml
endif
# Convenience flag: run against a LOCAL ../soil-id-algorithm checkout (mounts it
# and shadows the pinned soil-id release via PYTHONPATH) for an unreleased
# soil-id change. Prefer the one-shot form so it doesn't leak into later
# commands:  USE_LOCAL_SOILID=true make run
ifeq ($(USE_LOCAL_SOILID),true)
	DC_EXTRA_FILES += -f docker-compose.local-soilid.yml
endif
# Local S3: include a MinIO container only when the developer has opted in by
# setting AWS_S3_ENDPOINT_URL in their .env (the same var the app uses to target
# it, so container and app switch together). Unset -> no container, app uses the
# real AWS dev buckets (current behavior). Explicit LOCAL_S3_ENABLED=false forces
# it off even if the endpoint is set (e.g. pointing at a *remote* S3 endpoint).
LOCAL_S3_ENABLED ?= $(if $(AWS_S3_ENDPOINT_URL),true,false)
ifeq ($(LOCAL_S3_ENABLED),true)
	DC_EXTRA_FILES += -f docker-compose.s3.yml
endif
DC_FILE_ARG = --env-file $(ENV_FILE) -f docker-compose.$(DC_ENV).yml $(DC_EXTRA_FILES)
DC_RUN_CMD ?= docker compose $(DC_FILE_ARG) run --quiet-pull --rm web

# Command wrapper for test runs. The S3 tests mock S3 with moto, which only
# intercepts the DEFAULT AWS endpoint. A developer who opted into the local S3
# silo has AWS_S3_ENDPOINT_URL (+ AWS_S3_ADDRESSING_STYLE) set in their .env;
# left in place, django-storages points the app's storages at the real silo and
# the moto-mocked tests fail (NoSuchKey / EndpointConnectionError). This can't be
# fixed in a fixture/conftest: the storage singletons capture the endpoint at
# import (django.setup), before any test code runs. So strip the vars from the
# process env before pytest starts. CI ships env.sample with the endpoint
# commented, so CI is unaffected either way.
DC_TEST_CMD ?= $(DC_RUN_CMD) env -u AWS_S3_ENDPOINT_URL -u AWS_S3_ADDRESSING_STYLE

SCHEMA_BUILD_CMD = $(DC_RUN_CMD) python terraso_backend/manage.py graphql_schema --schema apps.graphql.schema.schema.schema --out=-.graphql
SCHEMA_BUILD_FILE = terraso_backend/apps/graphql/schema/schema.graphql
api_schema:
	$(SCHEMA_BUILD_CMD) > $(SCHEMA_BUILD_FILE)

check_api_schema:
	$(SCHEMA_BUILD_CMD) | diff $(SCHEMA_BUILD_FILE) -

check_migrations:
	$(DC_RUN_CMD) python terraso_backend/manage.py makemigrations --check --dry-run --no-input

api_docs: api_schema
	npx spectaql --one-file --target-file=docs.html --target-dir=terraso_backend/apps/graphql/templates/ terraso_backend/apps/graphql/spectaql.yml

backup: build_backup_docker_image
	@docker run --rm --env-file --mount type=bind,source=backup/url_rewrites.conf,destination=/etc/terraso/url_rewrites.conf,readonly backup/.env techmatters/terraso_backend

build_base_image:
	docker build --tag=techmatters/terraso_backend --file=Dockerfile .

build: build_base_image
	docker compose $(DC_FILE_ARG) build

check_rebuild:
	./scripts/rebuild.sh

clean:
	@find . -name *.pyc -delete
	@find . -name __pycache__ -delete

createsuperuser: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py createsuperuser

format:
	uv run --only-group lint ruff check terraso_backend --fix
	uv run --only-group lint ruff format terraso_backend

# DESTRUCTIVE - Only do this to your dev database
# ARGS=--deletion_gap=0   to hard-delete all soft-deleted rows
harddelete: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py harddelete $(ARGS)

install:
	uv sync --frozen --no-default-groups

install-dev:
	uv sync --frozen --group dev

# Dev tools ONLY (no project deps) — used by CI host for the soil-data step;
# deliberately avoids building fiona/gdal on the runner.
install-dev-tools:
	uv sync --frozen --only-group dev

lint: check_api_schema check_migrations
ifeq ($(DC_ENV),ci)
	# Disable Ruff cache in CI to avoid Docker permission failures
	$(DC_RUN_CMD) ruff check terraso_backend --no-cache
	$(DC_RUN_CMD) ruff format terraso_backend --diff --no-cache
else
	$(DC_RUN_CMD) ruff check terraso_backend
	$(DC_RUN_CMD) ruff format terraso_backend --diff
endif

lock:
	uv lock --upgrade

lock-package:
	uv lock --upgrade-package $(PACKAGE)

migrate: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py migrate --no-input $(APP_MIGRATION_NAME)

deploy:
	python terraso_backend/manage.py migrate --no-input
	python terraso_backend/manage.py collectstatic --no-input

makemigrations: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py makemigrations

showmigrations: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py showmigrations

print_migration_sql: check_rebuild
	$(DC_RUN_CMD) python terraso_backend/manage.py sqlmigrate $(APP_MIGRATION_NAME)

compile-translations:
	$(DC_RUN_CMD) django-admin compilemessages --locale=es --locale=en

generate-translations:
	$(DC_RUN_CMD) python terraso_backend/manage.py makemessages --locale=es --locale=en

translate: generate-translations compile-translations

generate-test-token:
	$(DC_RUN_CMD) python terraso_backend/manage.py generate_test_token --email $(email)

# Usage: make show-deletion-blockers user=<email-or-id>
# Lists the rows blocking a User's soft-delete (support diagnostic).
show-deletion-blockers:
	$(DC_RUN_CMD) python terraso_backend/manage.py show_deletion_blockers $(user)

# Usage: make project-site-areas [exclude=/abs/path/excluded_managers.csv] [ARGS="--output areas.csv --show-members"]
# For nonprofit reporting metrics
# CSV of the area (ha) each project's sites cover, plus the sum of project areas and the unique area covered. Use --output for a clean CSV, since make echoes the command into stdout. --show-members adds each project's approved members as "email (ROLE)"; the output then contains personal data.
# exclude= leaves out projects with an approved manager listed in that CSV's "email" column. Keep the file outside this public repo; it's mounted read-only into the container, which can't otherwise see it.
project-site-areas:
	$(if $(exclude),$(if $(wildcard $(exclude)),,$(error $(exclude) not found)))
	docker compose $(DC_FILE_ARG) run --quiet-pull --rm $(if $(exclude),-v "$(abspath $(exclude)):/tmp/excluded_managers.csv:ro") web \
		python terraso_backend/manage.py project_site_areas $(if $(exclude),--exclude-managers-file /tmp/excluded_managers.csv) $(ARGS)

setup-git-hooks:
	@pre-commit install

run: check_rebuild
	@./scripts/docker.sh "$(DC_FILE_ARG)"

# Convenience wrapper for `USE_LOCAL_SOILID=true make run` (see Makefile header).
run-local-soilid:
	@USE_LOCAL_SOILID=true $(MAKE) run

# Run with gunicorn to match production threading behavior.
# Unlike "make run", this does NOT auto-reload on code changes — restart manually.
# Reads WEB_CONCURRENCY and GUNICORN_CMD_ARGS from .env (same values used on Render).
# Useful for testing concurrency locally before deploying to production.
run-gunicorn: check_rebuild
	docker compose $(DC_FILE_ARG) run --rm -p 8000:8000 web \
		gunicorn config.wsgi:application \
		--bind 0.0.0.0:8000 \
		--chdir /app/terraso_backend

setup: build setup-pre-commit

start-%:
	@docker compose $(DC_FILE_ARG) up -d $(@:start-%=%)

stop:
	@docker compose $(DC_FILE_ARG) stop

test_unit: clean check_rebuild compile-translations
	if [ -z "$(PATTERN)" ]; then \
		$(DC_TEST_CMD) pytest terraso_backend -m "not integration"; \
	else \
		$(DC_TEST_CMD) pytest terraso_backend -m "not integration" -k "$(PATTERN)"; \
	fi

test_integration: clean check_rebuild compile-translations
	if [ -z "$(PATTERN)" ]; then \
		$(DC_TEST_CMD) pytest terraso_backend -m integration; \
	else \
		$(DC_TEST_CMD) pytest terraso_backend -m integration -k "$(PATTERN)"; \
	fi

test: test_unit test_integration

test_ci_unit: clean
	# Same action as 'test' but avoiding to create test cache
	$(DC_TEST_CMD) pytest -p no:cacheprovider terraso_backend -m "not integration"

test_ci_integration: clean
	# Same action as 'test' but avoiding to create test cache
	$(DC_TEST_CMD) pytest -p no:cacheprovider terraso_backend -m integration

connect_db:
	docker compose $(DC_FILE_ARG) exec db psql -U postgres -d terraso_backend

connect_soil_id_db:
	docker compose $(DC_FILE_ARG) exec soil-id-db psql -U postgres -d soil_id

bash:
	$(DC_RUN_CMD) bash

# Download data files needed for soil ID
# They're stored in Google Drive here: https://drive.google.com/drive/folders/1s1jNPyYCHy7FfWAhqmOBDliklzvfnKO_
# We'd like to remove the need for this step, which is tracked upstream here: https://github.com/techmatters/soil-id-algorithm/issues/51
# List of files:
#   1HpJK681LAbCkJE_Wqyb1ayP4Gb46zULD: LandPKS_munsell_rgb_lab.csv
#   1HWg2-PEvdeltf72XMeM_pc9TJWGJvyAV: gsmsoilmu_a_us.shx
#   1MoR5E3InvVNcMERvyMBK47iN3Imgx3TJ: gsmsoilmu_a_us.shp
#   1qBC624vGRIV5yht1itAPpifI9bU4ix_q: gsmsoilmu_a_us.sbx
#   1krQl5g5-UjmAuiBtv6aE1k49GHbvt8hQ: gsmsoilmu_a_us.sbn
#   1Vm0_0uw_QSszj6OEinmF5QyGNAJZp2zt: gsmsoilmu_a_us.prj
#   1v4I9edYf0ybls-vnfvmmLSPdDipmNSBS: gsmsoilmu_a_us.dbf
#   1PYk-aWaWFyABzP0-stgTaFI0Vp8rV5IM: SoilID_US_Areas.shz
download-soil-data:
	mkdir -p Data
	cd Data; \
	uv run --only-group dev gdown 1HpJK681LAbCkJE_Wqyb1ayP4Gb46zULD; \
	uv run --only-group dev gdown 1HWg2-PEvdeltf72XMeM_pc9TJWGJvyAV; \
	uv run --only-group dev gdown 1MoR5E3InvVNcMERvyMBK47iN3Imgx3TJ; \
	uv run --only-group dev gdown 1qBC624vGRIV5yht1itAPpifI9bU4ix_q; \
	uv run --only-group dev gdown 1krQl5g5-UjmAuiBtv6aE1k49GHbvt8hQ; \
	uv run --only-group dev gdown 1Vm0_0uw_QSszj6OEinmF5QyGNAJZp2zt; \
	uv run --only-group dev gdown 1v4I9edYf0ybls-vnfvmmLSPdDipmNSBS; \
	uv run --only-group dev gdown 1PYk-aWaWFyABzP0-stgTaFI0Vp8rV5IM \

