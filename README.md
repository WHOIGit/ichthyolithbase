# ichthyolithbase

Web UI for browsing canonical ichthyolith imagery, exploring append-only
provenance, and launching/monitoring `ichthyoflow` Prefect pipelines. Designed
to run alongside `ichthyolith-db`, Prefect, and S3/RustFS as a submodule of
`ichthyoflow-deploy`.

## Architecture

- **Framework:** Django 6.1 + `django-ninja` (`/api/v1/`), following the
  `labeltree-db` layout (`src/config/`, `src/accounts/`, `src/api/`,
  `src/webapp/`, `src/integrations/`).
- **Front end:** Server-rendered Django templates + vendored Bootstrap 5.3.8,
  HTMX 2.0.4, and Alpine.js (CSP build 3.17.5) in `src/static/vendor/` with
  static ES modules in `src/static/app/`. No npm build step and a strict
  Content Security Policy (`script-src 'self'`).
- **Database:** Lightweight SQLite (`DJANGO_SQLITE_PATH`, default
  `.run/ichthyolithbase.sqlite3`) for users, sessions, and UI configuration
  (such as Label Studio project mappings). All scientific catalogue data lives
  in `ichthyolith-db`.
- **Workspace separation:** Navigation visually separates two workflows:
  - **Canonical** (`/browse/`, `/rois/`): scientific browsing of registered
    fullframes and published canonical ROI products.
  - **Pipeline** (`/ffids/`, `/flows/`, `/models/`, `/labelstudio/`): S3 inbox
    adoption wizard, FFID stage pips, FFID/batch/object provenance views,
    Prefect flow launcher, ML model registry, and Label Studio project config.

## Development setup

```bash
cp dotenv .env
# Edit .env: set DJANGO_SECRET_KEY, DJANGO_SUPERUSER_PASSWORD, and
# ICHTHYOLITH_DB_TOKEN (from ../ichthyoflow-deploy/.env)

nix develop
pip install -e '.[dev]'

cd src
python manage.py migrate
python manage.py ensure_superuser
app-start   # http://localhost:8080/
```

The dev server defaults to port `8080` so it does not collide with
`ichthyolith-db` on port `8000`.

## Tests and linting

Inside `nix develop`:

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
