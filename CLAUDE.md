# CLAUDE.md

Context for Claude sessions in this repo. Humans: you want DEVELOPER.md.

## What this repo is

`f0rg3` (say "forge") is a **reference repo**: a small, complete FastAPI + SQLModel API to
copy from when starting new projects. No Copier, no cookiecutter: it stays a real app, and
`new_project.py` renames a fresh copy of it.
Every pattern here is meant to be copied, so consistency and clarity matter more than features.
The only resource is a deliberately boring `Item` (name, description, quantity). Keep it boring.

## Stack

- Python 3.14, managed with **uv** (`uv_build` backend, `src/` layout)
- FastAPI, SQLModel (on SQLAlchemy 2.1), pydantic v2, pydantic-settings
- Alembic for migrations, SQLite by default (`sqlite:///app.db`), Postgres via `APP_DB_URL` (psycopg included, tested in CI)
- structlog for logs
- pytest + FastAPI TestClient (needs `httpx2`, not `httpx`), Schemathesis for fuzzing
- ruff (lint + format), pyright (standard mode), pre-commit, GitHub Actions CI
- Image: distroless (`gcr.io/distroless/cc-debian13:nonroot`) + uv-installed Python, built only in CI, pushed to GHCR
- Releases: release-please (Conventional Commits), image published with SBOM, provenance and attestation

## Commands

```bash
uv sync                               # install
uv run alembic upgrade head           # migrate by hand (the app also does it at startup)
uv run f0rg3                          # run on :8000 with reload
uv run pytest                         # tests
uv run pre-commit run --all-files     # commit hooks: gitleaks, file checks, uv-lock, ruff, zizmor, typos
uv run pre-commit run --all-files --hook-stage pre-push   # pyright + pytest
uv run alembic revision --autogenerate -m "..."   # new migration after a model change
uv audit --locked --preview-features audit-command   # known vulnerabilities in the lockfile
uvx zizmor==1.33.1 --offline .github              # audit the workflows (must stay clean)
```

Before saying something is done: run both pre-commit commands above. Everything must be clean.

## Layout

```
src/f0rg3/
  main.py               entry point (`f0rg3` script), runs uvicorn
  logging.py            setup_logging(config): structlog + stdlib through one renderer (console or json)
  config/settings.py    Settings (BaseSettings, env prefix APP_), module-level `settings`
  db/session.py         module-level `engine`, get_session() dependency
  db/migrations.py      migrate_database() then check_database_is_migrated(), both used at startup
  models/__init__.py    imports every table model (Alembic needs this)
  models/item.py        ItemBase / Item / ItemCreate / ItemRead / ItemUpdate
  models/error.py       ErrorResponse {code, detail, request_id}, FieldError, ValidationErrorResponse (+ errors)
  api/app.py            create_app(config): DESCRIPTION, lifespan, middleware, error handlers, /health, /ready; `app = create_app()`
  api/errors.py         AppError, NotFoundError, register_error_handlers()
  api/middleware.py     RequestIdMiddleware (pure ASGI): X-Request-ID, contextvars, one "request" log line
  api/deps.py           SessionDep = Annotated[Session, Depends(get_session)]
  api/responses.py      NOT_FOUND (per route) and VALIDATION_ERROR (on the router) for `responses=`
  api/routes/item.py    APIRouter(prefix="/items"), get_or_404, the six CRUD routes
alembic/                env.py reads URL from settings; versions/ holds migrations
tests/conftest.py       `database_url` (SQLite, or Postgres with TEST_DB_URL), `fake_session`, `client` (uses it), `alembic_config`
tests/test_items.py     CRUD behavior + Swagger example checks
tests/test_fuzz.py      Schemathesis on every route in the OpenAPI schema
tests/test_app.py       health, ready, docs toggle, operation ids, migration check at startup
tests/test_migrations.py  migrations == models, and downgrade works
tests/test_errors.py    error shapes: 404, 405, 422 without input, 500 without internals
tests/test_logging.py   request id header and JSON log lines
new_project.py          run once in a copy of the template: renames everything, then deletes itself
tests/test_new_project.py  nothing of the template survives new_project.py (deleted with it)
.github/actions/build-image/action.yml   THE image recipe (Dockerfile written in a heredoc), smoke test, Trivy
.github/workflows/checks.yml    reusable: check (uv lock/audit, hooks, pyright, pytest), pytest on Postgres, zizmor, gitleaks, Semgrep, image
.github/workflows/ci.yml        PRs: calls checks.yml, plus dependency review
.github/workflows/codeql.yml    CodeQL on PRs, main and Mondays
.github/workflows/release.yml   main: checks.yml, then release-please, then publish to GHCR
.github/workflows/weekly.yml    Mondays: checks.yml + Trivy on the last published image
.github/renovate.json5          update PRs: deps, actions, hooks, images, Python
.github/rulesets/*.json         branch and tag rules, to import by hand in the GitHub settings
.github/dependabot.yml          uv + actions, 7-day cooldown
release-please-config.json, .release-please-manifest.json
SECURITY.md             how to report a vulnerability, and what is missing on purpose
```

## Conventions (follow them, they are the point of the repo)

**Models.** One resource = five models:
- `XBase` holds the shared fields;
- `X(table=True)` is the table, with `id: int | None = Field(default=None, primary_key=True)`;
- `XCreate` is the body for POST and PUT, `extra="forbid"`;
- `XRead` is the response, with a required `id`;
- `XUpdate` is the body for PATCH: all fields optional, does **not** inherit `XBase`, same constraints, `extra="forbid"`. NOT NULL columns are typed without `| None` but keep `default=None`, so an explicit `null` is a 422 and the schema says so.

Request models are `strict`. Integers get `le=MAX_INT`, strings use `Text` (no NUL character): without
those limits, Postgres turns them into a 500.

**Field docs.** SQLModel's `Field` has no `examples` parameter: use `schema_extra={"examples": [...]}`.
Pydantic's `Field` (in `models/error.py`) does take `examples=` directly.

**Routes.**
- Plain `def`, never `async def`: the session is synchronous.
- Function name = operation_id (`create_x`, `list_xs`, `get_x`, `replace_x`, `patch_x`, `delete_x`).
- Every route on `/{id}` gets `responses={**NOT_FOUND}` and uses `get_or_404`.
- PATCH uses `model_dump(exclude_unset=True)` + `sqlmodel_update`. PUT uses a full `model_dump()`.
- DELETE returns 204 with no body.
- List routes paginate with `offset` (≥ 0) and `limit` (1 to 100, default 20), ordered by id.
- Request bodies carry `Body(openapi_examples=...)`.

**Swagger examples are tested.** `EXPECTED` in `tests/test_items.py` maps every named example to
its status code. Adding or renaming an example means updating `EXPECTED`.
Never put `None` in an `openapi_examples` value: FastAPI strips it from the OpenAPI output, so the
example silently changes meaning. Test null cases in plain tests instead.

**Schema changes.** Alembic only. Never call `create_all()` in app code (tests may, on in-memory SQLite).
After changing a model:
- generate a migration, then read it;
- import any new table model in `models/__init__.py`;
- `test_migrations.py` fails if the models and the migrations drift apart.

**Settings.** New knobs go in `Settings` with an `APP_` env var. Add them to `.env.example` too.
`create_app(config)` takes a `Settings`, so tests build apps with custom settings instead of patching.

**Errors.**
- Raise `NotFoundError(...)` or another `AppError` subclass (with its own `status_code` and `code`), never `HTTPException`.
- Every error body is `{"code", "detail", "request_id"}`, plus `errors` for 422.
- Never put internals (tracebacks, `input`, `ctx`) in a response.
- Routes on `/{id}` declare `responses={**NOT_FOUND}`, routes with a body `{**BAD_REQUEST}`. `VALIDATION_ERROR` is declared once, on the router.

**Logs.**
- Use `structlog.get_logger(__name__)`. The request id is added automatically through contextvars.
- Bind extra per-request context with `bind_contextvars`.
- Never turn `show_locals` on in tracebacks: it writes secrets to the logs.

**Supply chain (don't loosen any of it).**
- `uv.lock` + `--locked` everywhere.
- `[tool.uv]` keeps `exclude-newer = "7 days"`, `no-build = true`, one explicit PyPI index and `required-version`.
- Dependency floors in `pyproject.toml` stay loose (`>=X.Y`). A floor newer than 7 days won't resolve.
- GitHub Actions are pinned to full commit SHAs with a `# vX.Y.Z` comment, and in-repo actions use `$/`.
- `permissions: {}` at the workflow level, commented job-level permissions, `persist-credentials: false`.
- Base images in the recipe and containers in `checks.yml` are pinned by `tag@digest` (Renovate needs both).
- A new version pinned somewhere Renovate can't see needs a `customManagers` entry in `.github/renovate.json5`.

**Image.**
- **Never add a Dockerfile to the repo.** The recipe lives only in `.github/actions/build-image/action.yml`.
- Migrations run in the app's lifespan (`migrate_database`), never in the entrypoint or `CMD`.
- It must run with the lockdown flags of the smoke test (read-only disk, no capabilities). `/health` never touches the database, `/ready` does.
- Swagger is off in the image (`APP_DOCS_ENABLED=false`), and the smoke test checks it.
- Publishing never rebuilds: push by digest, test that digest, then tag it. Nothing releases before `checks.yml` is green.

**Commits.** Conventional Commits (`feat:`, `fix:`, `chore:`...): release-please derives versions from them.
- After the type: short, human, same tone as the comments (`ci: let the robots do the boring part`).
- One logical step per commit. The commit-msg hook checks the format.
- No `Co-Authored-By` or "generated with" trailers.

**Hooks.** Never commit with `--no-verify`. Hook revs are frozen SHAs at least 7 days old.
Keep the ruff, uv, zizmor and gitleaks hook versions in sync with `uv.lock`, `required-version` and `checks.yml`.
Deliberate typos go in `[tool.typos.default.extend-words]`.

## Writing style (important)

- **Everything in the repo is English**: code, comments, docstrings, Swagger text, docs, commit messages.
- **Comment tone**: a chill, laid-back colleague who explains things simply, as if the reader
  had never seen any of it ("Not found? 404. That's it. That's the logic.").
  - Humor stays light and rare, about one touch per file. Nerd references stay discreet.
  - Never mean, at most a mild swear.
  - Every comment must still be useful with the joke removed.
  - Comments explain *why*, never paraphrase the code.
- **API responses stay plain** (`"Item not found"`). The jokes live in comments, docs and the Swagger description.
- **No AI-flavored writing**: no emojis, no "robust/seamless/comprehensive/leverage", no walls of bullet points.

## Keeping this file public

This file is versioned and anyone can read it. Only put project facts here: no names, no personal
preferences, no local paths, no internal URLs, no unfixed security problems. Personal notes go in
`CLAUDE.local.md`, which git ignores.

## Gotchas already hit

- The app migrates its database at startup. With `APP_AUTO_MIGRATE=false` it only checks, and refuses to start
  when behind (`DatabaseNotMigratedError`): run `uv run alembic upgrade head`, don't disable the check.
  `APP_CHECK_MIGRATIONS=false` skips both. It's for tests and edge cases.
- `migrate_database` runs everything on one connection, the one holding the Postgres advisory lock. `alembic/env.py`
  must use it (`config.attributes["connection"]`) and skip `fileConfig`, which would replace the app's log handlers.
- Alembic keeps its context in globals: test concurrent migrations with processes, not threads.
- In-memory SQLite in tests needs `StaticPool` + `check_same_thread=False`. Without them, each thread gets its own empty database.
- ruff sees the local `alembic/` folder and thinks `alembic` is first-party. `known-third-party = ["alembic"]` fixes it, so keep it.
- Migrations import `sqlmodel.sql.sqltypes` (not plain `sqlmodel`), otherwise pyright flags `sqlmodel.sql`.
  The template `alembic/script.py.mako` already does this.
- `render_as_batch=True` in `alembic/env.py` is for SQLite's limited ALTER TABLE. Keep it.
- `@asynccontextmanager` functions are annotated `-> AsyncGenerator[None]`, not `AsyncIterator` (deprecated in typeshed).
- Don't import from `tests.conftest` or between test modules: `tests/` is not a package. Share helpers through fixtures.
- `alembic/env.py` calls `fileConfig(..., disable_existing_loggers=False)`. Without it, running migrations from
  Python (the tests do) silently mutes the app's loggers.
- uvicorn's access log is muted on purpose in `setup_logging`: the middleware logs requests with the request id.
- The standalone Python ships pip with an old vendored setuptools that Trivy flags. The recipe deletes pip from the image.
- release-please bumps the version in `uv.lock` through a `toml` updater whose jsonpath is
  `$.package[?(@.name.value=='f0rg3')].version`. The `.value` is required (tested against release-please 17).
- SQLModel's `Field(regex=...)` is silently ignored. Use `Annotated[str, StringConstraints(pattern=...)]`.
- Alembic's config treats `%` as special: escape URLs with `.replace("%", "%%")` before `set_main_option`.
- Tests that need a database take `database_url` (or `client`), never a hardcoded SQLite URL: CI runs them on Postgres too.
- Don't add Semgrep's `p/github-actions` pack: it flags `uses: $/...` as unpinned. zizmor covers the workflows.
- Attestations need a public repo (or GitHub Enterprise), so `release.yml` skips that step while the repo is private.
- `uv audit` is a preview command: it needs `--preview-features audit-command`.
- `new_project.py` edits the docs by heading and by exact sentence. Reworded one? Update the script, `test_new_project.py` fails until you do.
- A logging test must build its app inside the test (not in a fixture), so the handler writes to the stdout capsys watches.
- A test that builds its own app and hits the database must override `get_session` with `fake_session`.
  Otherwise it reads the local `app.db`: green on your machine, red in CI.

## Out of scope unless asked

- Authentication.
- BigQuery: the intended pattern is Postgres for the API + replication to BigQuery (EXTERNAL_QUERY or Datastream).
  The API never writes to both databases.
- Committing or pushing: only when asked.
