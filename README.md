# ichthyolithbase

Web UI for browsing canonical ichthyolith imagery, exploring append-only
provenance, and launching/monitoring `ichthyoflow` Prefect pipelines. Designed
to run alongside `ichthyolith-db`, Prefect, and S3/RustFS as a submodule of
`ichthyoflow-deploy`.

## Architecture

- **Framework:** Django 6.1 + `django-ninja` (`/api/v1/`), following the
  `labeltree-db` layout (`src/config/`, `src/accounts/`, `src/api/`,
  `src/webapp/`, `src/integrations/`).
- **Front end:** Server-rendered Django templates + vendored Bootstrap 5.3.8
  and Alpine.js (CSP build 3.17.5) in `src/static/vendor/` with static ES
  modules in `src/static/app/`. No npm build step and a strict Content Security
  Policy (`script-src 'self'`).
- **Workspace separation:** Navigation and page layouts visually separate two
  workflows:
  - **Canonical** (`/browse/`, `/rois/`): scientific browsing of registered
    slide sections, fullframes, and published canonical ROI products.
  - **Pipeline** (`/provenance/`, `/flows/`, `/ops/`): append-only mark/draft
    provenance, Prefect flow launches and run monitoring, inbox staging, and
    ML model registry inspection.
- **Upstream clients (`src/integrations/`):** Thin `httpx` and `boto3` wrappers
  for `ichthyolith-db`, the Prefect 3 API, and S3/RustFS, keeping the web
  container independent of ML/pipeline dependencies.

## Development setup

```bash
cp dotenv .env
# Edit .env: set DJANGO_SECRET_KEY, DJANGO_SUPERUSER_PASSWORD, and
# ICHTHYOLITH_DB_TOKEN (from ../ichthyoflow-deploy/.env)

nix develop
pip install -e '.[dev]'

db-start
cd src
python manage.py migrate
python manage.py ensure_superuser
app-start   # http://localhost:8080/
```

The dev server defaults to port `8080` so it does not collide with
`ichthyolith-db` on port `8000`.

### Database options

- **PostgreSQL (default in `dotenv`):** Set `POSTGRES_DB` (and `POSTGRES_USER`,
  etc.) to use local Postgres via `db-start` in `nix develop`, or the shared
  Postgres container in `ichthyoflow-deploy` (`compose.dev.postgres.yaml` /
  production).
- **SQLite fallback:** Leave `POSTGRES_DB` empty to store Django's own state
  (users, sessions, UI metadata) in SQLite (`DJANGO_SQLITE_PATH`, default
  `.run/db.sqlite3`), matching `ichthyoflow-deploy/compose.dev.yaml` when
  running without Postgres.

## Tests and linting

Inside `nix develop` (with `db-start` if using Postgres):

```bash
ruff check src
cd src
pytest -q                          # all tests, including Playwright browser checks
pytest -q --ignore=webapp/tests    # unit/API tests without Chromium
```

Tests never call live `ichthyolith-db`, Prefect, or S3 services (`src/conftest.py`
stubs all upstream transports by default).

## Associated repos

- [ichthyolith-db](https://github.com/WHOIGit/ichthyolith-db): catalogue REST
  service and Improv provenance store
- [ichthyoflow](https://github.com/WHOIGit/ichthyoflow): Prefect flows and
  pipeline workers
- [ichthyoflow-deploy](https://github.com/WHOIGit/ichthyoflow-deploy): release
  stack, image builds, and compose definitions
