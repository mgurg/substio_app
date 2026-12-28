# Substio API

[![Tests](https://github.com/mgurg/substio_app/actions/workflows/manual-tests.yml/badge.svg)](https://github.com/mgurg/substio_app/actions/workflows/manual-tests.yml)

Substio is a FastAPI backend for managing legal representation offers. It stores offers and locations, and supports search by location and legal role.

## What it provides

- Offer creation, review, search, and similar-offer lookup
- City and facility lookup for location-based filtering
- Optional email and Slack notifications
- PostgreSQL persistence with Alembic migrations

## Stack

Python 3.12+, FastAPI, SQLAlchemy 2.1 async, PostgreSQL, Alembic, Pydantic 2, uv, and pytest.

## Run locally

Docker and Docker Compose are required for the application and PostgreSQL. Copy the example environment file and set the database values for the Compose service:

```bash
cp app/.env.sample app/.env
```

Set `DB_HOST=db`, `DB_DATABASE=pg_db`, `DB_USERNAME=postgres`, and `DB_PASSWORD=postgres` in `app/.env`. Add API keys only for the integrations you intend to use. To enable the interactive API docs, set `APP_API_DOCS=/openapi.json`.

```bash
docker compose up --build -d
docker compose exec web .venv/bin/alembic upgrade head
curl http://localhost:5000/health
```

The health endpoint returns `{"status":"OK"}`. With OpenAPI enabled, the interactive docs are at `http://localhost:5000/docs`.

## Migrations

The application does not run migrations by itself. After deploying a version with a new file in `migrations/versions/`, run them at once in the container (in Coolify: the terminal of the application; the working directory is `/src`):

```bash
.venv/bin/alembic current        # revision of the database
.venv/bin/alembic upgrade head   # run all outstanding migrations
```

From the server, without entering the container: `docker exec -it <container> .venv/bin/alembic upgrade head`.

| Command | Purpose |
| --- | --- |
| `.venv/bin/alembic history` | List the migrations |
| `.venv/bin/alembic show <revision>` | Details of one migration |
| `.venv/bin/alembic downgrade -1` | Undo the latest migration; return to the previous application version first |
| `uv run alembic revision -m "add XXX"` | New migration, locally; write its content by hand |

## API overview

| Route | Purpose |
| --- | --- |
| `GET /health` | Health check |
| `/offers` | Create, list, and search offers |
| `/offers/raw` | Admin: list and view all offers |
| `/places` | Look up cities and facilities |

Offer and place routes require an `Authorization: Bearer <token>` header with any 31 characters, which is not a protection. Admin routes (`/offers/raw`, `PATCH /offers/{uuid}`, `/offers/{uuid}/similar`, `POST /places`) also require `X-Admin-Key` equal to `APP_ADMIN_KEY`. See the route definitions in [`app/controller/`](app/controller/) for available operations and parameters.

## Develop and test

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) and make sure Docker is running. Integration tests use Testcontainers to start PostgreSQL.

```bash
uv sync --locked
uv run pytest -q
```

Run only tests that do not need Docker:

```bash
uv run pytest -m 'not integration' -q
```

Dependencies are declared in [`pyproject.toml`](pyproject.toml) and locked in [`uv.lock`](uv.lock). To refresh the lockfile, run `uv lock --upgrade`.

## Project layout

| Directory | Responsibility |
| --- | --- |
| `app/controller/` | HTTP routes |
| `app/services/` | Business logic |
| `app/repositories/` | Database queries |
| `app/database/models/` | SQLAlchemy models |
| `app/infrastructure/` | Notification integrations |
| `migrations/` | Alembic migrations |
| `tests/` | Unit and integration tests |
