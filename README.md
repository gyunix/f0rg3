# f0rg3

Say "forge". The zero and the three are doing their best.

The base of the base. A small FastAPI + SQLModel API that does one thing: CRUD on items.
It's not here to impress anyone. It's here so you can copy stuff from it instead of
googling the same five things every time you start a project.

## Run it (it's three commands, you'll survive)

You need [uv](https://docs.astral.sh/uv/). uv takes care of Python 3.14 for you.

```bash
uv sync                       # install everything
uv run alembic upgrade head   # create the database
uv run f0rg3                  # start the server
```

Skipped the migration step? The app refuses to start and tells you so. Just run it.

Now open http://127.0.0.1:8000/docs. See the endpoints? Click one. Click "Execute".
Boom, JSON. That's an API. You did it.

Settings come from `APP_*` env vars or a `.env` file. `.env.example` lists them all.
Copy it to `.env` if you want to change something. The defaults work fine.

## Tests and the boring-but-important stuff

```bash
uv run pytest                 # tests
uv run ruff check .           # lint
uv run ruff format .          # format
uv run pyright                # types
uv run pre-commit install     # hooks on commit, message and push. Once, then forget
```

CI runs all of this on every PR and on main, plus the same tests on Postgres, a secret
scan, Semgrep, CodeQL, a workflow audit and an image build. Once a week it looks again, in case the world got worse. If it's red,
it's not GitHub's fault.

## Run the image

Releases publish a distroless image to GHCR. There's no Dockerfile in the repo, that's not a
mistake: CI builds the image, nobody else. The recipe is in `.github/actions/build-image/`.

```bash
IMAGE=ghcr.io/<owner>/<repo>:<version>
LOCKED="--read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges --memory 256m --pids-limit 100"
docker run --rm $LOCKED -v api-data:/app/data $IMAGE alembic upgrade head   # migrate first, always
docker run -d $LOCKED -p 8000:8000 -v api-data:/app/data $IMAGE             # then run
```

`$LOCKED` is optional, and you should still use it. If someone gets in, there's nothing to write to
and nothing to become.

On Postgres? Drop the volume and add `-e APP_DB_URL=postgresql://user:password@host/db?connect_timeout=5`
to both commands. `/health` says the app is alive, `/ready` says the database answers too.

Logs come out as JSON. Swagger is off, strangers don't need a map. Want it anyway? Add
`-e APP_DOCS_ENABLED=true`. The data lives in the `api-data` volume. Don't lose it.

The volume goes on `/app/data`. Not `/app`. On `/app`, your database disappears with every container, and
the volume keeps a copy of the old code that runs instead of the new one after an update.

## Releasing

Write commit messages like `feat: add orders` or `fix: handle empty names`
([Conventional Commits](https://www.conventionalcommits.org/)). release-please opens a release PR.
Merge it, and the image gets built, tested, scanned and published. If the checks are red, nothing ships. That's it, you're a release engineer now.

## What's where

```
src/f0rg3/
  api/app.py            the app itself: create_app(), Swagger text, /health, /ready
  api/routes/item.py    the item endpoints. Copy this one.
  api/deps.py           SessionDep, so endpoints get a database session
  api/responses.py      documented error responses (NOT_FOUND, VALIDATION_ERROR)
  api/errors.py         AppError, NotFoundError, and the handlers that shape every error
  api/middleware.py     request id on every request and every log line
  models/item.py        the five Item models. Copy this one too.
  models/error.py       what an error looks like
  db/session.py         the engine and get_session
  db/migrations.py      the "is the database migrated?" check at startup
  config/settings.py    settings, read from APP_* env vars
  logging.py            structlog setup, console or JSON
alembic/                migrations
tests/                  tests, obviously
.github/                CI, release, Dependabot, and the image recipe
```

## The house rules

- Everything lives under `/api/v1`.
- `PUT` replaces the whole thing. Send every field, or get a 422.
- `PATCH` changes only what you send. Missing field means "don't touch it".
- Unknown fields get a 422. The API won't guess what you meant by `quantiy`.
- Errors look like `{"code": "...", "detail": "...", "request_id": "..."}`, and Swagger documents them.
- Every response has an `X-Request-ID` header. Quote it when something breaks.
- Lists are paginated with `offset` and `limit`, 100 max.
- The schema belongs to Alembic, not to `create_all()`. One day you'll have real data
  and you'll be glad.

## Add a resource

Say you want `Order`. Take it slow, it's mostly copy-paste.

1. Copy `models/item.py` to `models/order.py`, rename everything, change the fields.
2. Import the table in `models/__init__.py`. Forget this and Alembic won't see it.
3. Copy `api/routes/item.py` to `api/routes/order.py` and do the same.
4. Add `app.include_router(order.router, prefix=config.api_prefix)` in `api/app.py`.
5. Generate the migration, then read it. Yes, read it. Autogenerate is good, not psychic.
   ```bash
   uv run alembic revision --autogenerate -m "create order table"
   uv run alembic upgrade head
   ```
6. Copy `tests/test_items.py`, adapt it, and add your operation ids in `tests/test_app.py`.

If you change a model and forget step 5, `tests/test_migrations.py` will tell you.
Nothing personal.

## Start a new project from this

It's a reference repo, not a generator. Copy it, then:

1. Rename `src/f0rg3` and every `f0rg3` import.
2. Change `name`, `description` and the script in `pyproject.toml`, and the links in `SECURITY.md`.
3. Delete the Item stuff you don't need: models, routes, tests, migration.
4. Delete `alembic/versions/*` and generate a fresh first migration.
5. Change the title and the description in `api/app.py`. "Proud of you, champ" maybe
   doesn't belong in your client's API. Maybe it does. Your call.

## Want more?

`DEVELOPER.md` explains how it all fits together and why. Read it before changing the patterns.
`CLAUDE.md` is the same story, condensed for Claude sessions.

Found a security problem? `SECURITY.md`, not a public issue.

## License

MIT, see `LICENSE`. Copy it, change it, sell it. Keep the license text with it, and if it breaks,
it's yours now.
