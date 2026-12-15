# DEVELOPER.md

So you want to work on this repo, or build something on top of it. Good. Sit down.
The README gets you running. This file tells you how the thing works and why it's built this way,
so you don't undo a decision that cost someone an afternoon.

## The idea

This is a reference repo. You copy stuff out of it. That's the whole business model.

So the rules are a bit different from a normal project:

- Every pattern should be the one you'd want copied. A shortcut here becomes a shortcut in ten projects.
- One example resource (`Item`), done properly, beats five half-done ones.
- Boring is a feature. `Item` has a name, a description and a quantity. Nobody needs a lore document to understand it.
- Comments explain why. The code already says what.

## How a request travels

Say you `POST /api/v1/items/`. Here's the trip:

1. `api/app.py` built the app with `create_app()`. At startup, the lifespan ran the missing
   migrations. If that fails, the app doesn't start at all.
2. `RequestIdMiddleware` gives the request an id and binds it to the logging context. From now on,
   every log line carries it.
3. The router in `api/routes/item.py` matches the route. FastAPI validates the body against `ItemCreate`.
   Wrong type, missing field, unknown field: 422, your function never runs.
4. `SessionDep` (in `api/deps.py`) calls `get_session()` from `db/session.py`, which hands out a session
   on the one shared engine.
5. Your function does its thing: `Item.model_validate(data)`, add, commit, refresh.
6. FastAPI filters the return value through `response_model=ItemRead` and sends JSON back.
   The middleware adds the `X-Request-ID` header and logs one `request` line.
7. The session closes on its own. You didn't have to do anything. Enjoy it.

Routes are plain `def` on purpose. The session is synchronous, so FastAPI runs them in a threadpool.
Make them `async def` and every database call blocks the event loop. Don't.

## The five models

Every resource has five models. It looks like overkill until the day you need it.

| Model | Job |
|---|---|
| `ItemBase` | shared fields and their constraints, never used directly in routes |
| `Item` | the table (`table=True`), the id comes from the database |
| `ItemCreate` | what POST and PUT accept, everything required, unknown fields forbidden |
| `ItemRead` | what the API returns, same fields plus a required `id` |
| `ItemUpdate` | what PATCH accepts, everything optional |

A few things that aren't obvious:

- `ItemUpdate` doesn't inherit `ItemBase`. It can't: a subclass can't make required fields optional
  without redeclaring them. So it redeclares them, **with the same constraints**. Otherwise PATCH lets in
  the garbage POST refuses.
- `extra="forbid"` lives only on the request models. A typo like `quantiy` gets a 422 instead of being
  silently ignored. Not on the table, not on `ItemRead`.
- In PATCH, a missing field means "don't touch it". A field sent as `null` means "set it to null".
  Fine for `description`, which is nullable. Not fine for `name` and `quantity`, so those
  two are typed without `| None`, and an explicit null is a 422 instead of a 500 from the database.
  Their default is still `None`. Looks odd, but defaults aren't validated, and the docs come out right.
- Request models are `strict`: `"3"` and `false` aren't numbers here.
- Put a ceiling on integers (`le=MAX_INT`) and use `Text` for strings. Postgres has limits, and
  without ours in front, hitting them is a 500.
- SQLModel's `Field` takes a `regex=` and silently ignores it. Use a type with `StringConstraints`, like `Text`.
- SQLModel's `Field` has no `examples=`. Use `schema_extra={"examples": [...]}`. Yes, it's annoying.

## PUT vs PATCH

Both update. They don't agree on what that means.

- **PUT** replaces the whole item. Body is `ItemCreate`, everything required, and it uses a full
  `model_dump()`. A field you leave out goes back to its default, which is why PUT without
  `description` wipes it.
- **PATCH** changes what you send and nothing else. `model_dump(exclude_unset=True)` is the trick.

Neither creates an item that doesn't exist. Unknown id is a 404, because ids belong to the database.

## Errors

Every error has the same shape, no exceptions (well, all the exceptions, that's the point):

```json
{"code": "not_found", "detail": "Item not found", "request_id": "3f2b9c1e..."}
```

- `code` is for programs. Stable, snake_case, switch on it.
- `detail` is for humans. It can change wording whenever, don't parse it.
- `request_id` matches the `X-Request-ID` header and every log line of that request.
  "It broke" plus a request id is a bug report. "It broke" alone is a riddle.
- 422s add `errors`: one entry per bad field, with `loc`, `msg` and `type`.

Where it comes from: `api/errors.py`.

- Raise `NotFoundError("Item not found")`, or any subclass of `AppError`. Not `HTTPException`.
  A new kind of error is a three-line subclass with its own `status_code` and `code`.
- `register_error_handlers()` turns everything into that shape: our `AppError`s, Starlette's own
  errors (unknown route, wrong method), validation errors, and anything that blows up (a 500).
- A 500 says "Something broke on our side." and nothing else. The traceback goes to the logs,
  never to the client.
- Validation errors don't echo `input` back. The client sent it, they know what it was, and it
  might be a password. `ctx` goes too: it can hold exception objects that don't even serialize.

Docs: `NOT_FOUND`, `BAD_REQUEST` (routes with a body) and `VALIDATION_ERROR` in `api/responses.py` plug the models into Swagger.
`VALIDATION_ERROR` sits on the router, so every route gets it, and it also stops FastAPI from
documenting its default 422 shape, which we don't send anymore.

`responses=` is documentation only: FastAPI doesn't check your exceptions match it. That's why
the tests validate real error bodies against the models (`assert_is_documented_error`,
`tests/test_errors.py`). Changing the format? Change the tests first and watch them yell.

## Logs and request ids

`logging.py` sets up one pipeline for everything: our structlog calls, uvicorn, alembic,
SQLAlchemy. Same processors, one renderer at the end:

- `APP_LOG_FORMAT=console`: colors, for your terminal.
- `APP_LOG_FORMAT=json`: one JSON object per line, for whatever eats your logs. The image uses this.

The request id:

- `RequestIdMiddleware` (`api/middleware.py`) reuses the caller's `X-Request-ID` if it looks sane
  (letters, digits, `._-`, 64 chars max), otherwise makes a new one.
- It binds it with `structlog.contextvars`, so every log line during that request gets it,
  including the ones from routes running in the threadpool.
- It logs one `request` line per request with method, path, status and duration. uvicorn's own
  access log is muted: it said the same thing without the useful parts.
- It's a plain ASGI middleware, not `BaseHTTPMiddleware`, so it still logs the request when
  an endpoint crashes.

Tracebacks never include local variables (`show_locals=False`). structlog does it by default, and
that's how the database password ends up in your log aggregator. Leave it off, even "just to debug".

Want something in every log line of a request (a user id, a tenant)? `bind_contextvars(user_id=...)`.

One trap, already stepped in: `logging.config.fileConfig()` disables every existing logger by
default. `alembic/env.py` calls it, so running migrations from Python muted the app's loggers.
It now passes `disable_existing_loggers=False`. Leave it.

## Swagger

The docs are part of the product here, so they get some care:

- Field descriptions and examples live on the models.
- Named request examples (`openapi_examples`) give you a dropdown in Swagger. Each one is tested:
  `EXPECTED` in `tests/test_items.py` says what status code it should get. Add an example, add a line there.
- Never put `None` in an example. FastAPI drops `None` values when it builds the OpenAPI document,
  so `{"description": null}` would show up as `{}`, a completely different request. Learned the hard way.
- Operation ids are the function names (`create_item`, `patch_item`...) thanks to `operation_id_from_name`.
  Name your functions like you mean it, generated clients will use those names.
- `/health` and `/ready` exist but are hidden from the docs (`include_in_schema=False`). See "Health checks".
- `APP_DOCS_ENABLED=false` turns off `/docs`, `/redoc` and `/openapi.json`. The image already does it for you.

## Database and migrations

The schema belongs to Alembic. The app runs the missing migrations when it starts, and never
creates a table any other way.

Changing a model goes like this:

```bash
# edit the model, then:
uv run alembic revision --autogenerate -m "add price to item"
# now READ the generated file in alembic/versions/
uv run alembic upgrade head
```

Read the migration, seriously, and before you restart the app: it applies whatever it finds. Autogenerate is good, not psychic:

- A renamed column shows up as drop + add, which throws the data away. Rewrite it with
  `op.alter_column(..., new_column_name=...)`.
- Type changes and server defaults are sometimes missed.
- A new table that isn't imported in `models/__init__.py` is invisible to Alembic.

How it's wired:

- `alembic/env.py` takes the URL from the app settings, unless one was already set (that's how the
  tests point it at a temp database). One source of truth for the URL.
- `render_as_batch=True` because SQLite can barely ALTER anything. Batch mode rebuilds the table instead.
- The migration template imports `sqlmodel.sql.sqltypes`, because generated migrations use `AutoString`.
- Migration files are named `YYYY_MM_DD_<rev>_<slug>.py`, so they sort by date in your file explorer.

The safety nets:

- **At startup**: `migrate_database()` runs what's missing, then `check_database_is_migrated()` compares
  the database with the latest migration. Still not there? The app refuses to start.
- **In tests**: `test_migrations.py` applies all migrations to a fresh database and compares the
  result with the models. Forgot to generate a migration? Red. It also checks that downgrade works.

Migrating at startup, the fine print:

- On Postgres, replicas take a lock. The first one migrates, the others wait, then start normally.
- SQLite has no such lock. One replica only. Need more? That's what Postgres is for.
- The app isn't up until the migration is done. If yours are slow, give Kubernetes a `startupProbe` on
  `/health` with some patience, or it kills the pod in the middle.
- The app's Postgres user needs the right to change the schema.
- Everything runs in one transaction, so `CREATE INDEX CONCURRENTLY` won't work.

One of these is a problem? Set `APP_AUTO_MIGRATE=false` and run `alembic upgrade head` yourself before
each deploy. Forget it and the app refuses to start, which beats a 500 on the first request.

Going to Postgres: change `APP_DB_URL` to `postgresql://user:password@host/db?connect_timeout=5`.
That's it, the driver (`psycopg`) is already in there, and CI runs the tests on both. Special
characters in the password must be percent-encoded (`@` is `%40`). Keep the `connect_timeout`:
without it, a database that doesn't answer keeps your requests hanging for ages.

## Health checks

- **`/health`**: the process is alive. Says nothing about the database, on purpose. If it fails, restart.
- **`/ready`**: the database answers. If it fails (503, `not_ready`), stop sending traffic, don't restart.

On Kubernetes that's your liveness and readiness probes, in that order. Swap them and one Postgres
hiccup restarts every replica at the same time. The image's Docker healthcheck uses `/health`.

## Tests

```bash
uv run pytest

# Same tests on Postgres, like CI does
docker run -d --rm --name pg -e POSTGRES_PASSWORD=test -p 127.0.0.1:5432:5432 postgres:18
TEST_DB_URL=postgresql://postgres:test@127.0.0.1:5432/postgres uv run pytest
docker stop pg
```

- On Postgres, each test gets its own schema, dropped at the end.
- `test_fuzz.py` is Schemathesis: it reads the OpenAPI schema and sends garbage to every route. New
  routes are covered as soon as they're in the docs. It's random, so it can find something new in a PR
  that didn't cause it. That's still a bug. It prints a `curl` to reproduce it: fix it, and add a
  normal test so it stays fixed.
- Need a database in a test? Take the `database_url` fixture, it works on both.
- The `client` fixture gives every test a fresh in-memory SQLite, injected through `app.dependency_overrides`.
  `StaticPool` keeps one connection across threads. Without it each thread gets its own empty database,
  and you lose an afternoon wondering where your table went.
- Tests use `create_all()` for speed. That's fine because the migrations have their own test.
- Need different settings? Build an app with `create_app(Settings(...))`. Don't monkeypatch the global.
- `tests/` isn't a package. Don't import from `conftest.py` or from another test file. Share things
  through fixtures (see `alembic_config`).

What's worth testing for a new resource, roughly what `test_items.py` does:

- the happy path of each route;
- 404s, validated against `ErrorResponse`;
- 422s: bad values, unknown fields, nulls in PATCH;
- that PATCH leaves the other fields alone;
- that the Swagger examples do what they say.

## Quality tools

| Tool | What | When |
|---|---|---|
| ruff | lint, format and security rules, config in `pyproject.toml` | every commit and CI |
| pyright | types, standard mode | every push and CI |
| pytest | the tests | every push and CI |
| pre-commit | runs the hooks below | after `uv run pre-commit install`, and in CI |
| GitHub Actions | see "CI" below | every PR, every push to main, every Monday |

The hooks, by the moment they get in your way:

- **On commit** (fast): gitleaks for secrets, the basic file checks, `uv-lock`, ruff, zizmor for
  the workflows, typos.
- **On the message**: Conventional Commits, because release-please reads them. After the `type:`,
  write like a person: `feat: press the button, get some json`.
- **On push** (slower): pyright and pytest, with the versions from `uv.lock`.

CI runs the commit hooks again on every file, so `--no-verify` only delays the bad news. The
gitleaks hook only reads staged changes and CI has none, so there a separate job scans the whole history.

A typo you made on purpose goes in `[tool.typos.default.extend-words]`, like `quantiy`.

What's not in there, and why: hadolint (no Dockerfile), bandit (ruff's `S` rules do it), mypy
(pyright's already here), actionlint (its last release predates the `$/` syntax we use),
`uv audit` (needs the network, so CI does it).

Two config bits you might be tempted to remove. Don't:

- `known-third-party = ["alembic"]` in ruff. The local `alembic/` folder makes ruff think `alembic` is our code.
- `extend-exclude = ["alembic/versions"]` in ruff. Generated migrations aren't worth arguing with.

## Settings

Everything is in `config/settings.py`, overridable with `APP_*` env vars or a `.env` file.

| Variable | Default | What |
|---|---|---|
| `APP_DB_URL` | `sqlite:///app.db` | database URL, relative to where you start the app |
| `APP_DB_ECHO` | `false` | print every SQL query |
| `APP_API_PREFIX` | `/api/v1` | prefix for the business routes |
| `APP_DOCS_ENABLED` | `true` (`false` in the image) | serve Swagger, ReDoc and the OpenAPI schema |
| `APP_AUTO_MIGRATE` | `true` | run the missing migrations at startup |
| `APP_CHECK_MIGRATIONS` | `true` | refuse to start on an unmigrated database. `false` also turns off `APP_AUTO_MIGRATE` |
| `APP_ALEMBIC_INI` | `alembic.ini` | where alembic.ini lives, relative to where you start the app |
| `APP_LOG_FORMAT` | `console` | `console` or `json` |
| `APP_LOG_LEVEL` | `INFO` | the usual levels |

New setting? Add it to `Settings`, to `.env.example`, and to this table.

## CI

The jobs are in `.github/workflows/checks.yml`. It doesn't run by itself, three workflows call it:

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every PR | the checks |
| `release.yml` | every push to main | the checks, then release-please, then maybe the image |
| `weekly.yml` | Monday morning, or by hand | the checks, plus a scan of the last published image |

The checks:

- **Lint, types, tests**: `uv sync --locked`, `uv lock --check`, `uv audit`, the commit hooks, pyright, pytest.
- **Tests on Postgres**: the same tests, on the database you'd use in prod.
- **Audit workflows**: zizmor reads the workflows and complains about the usual GitHub Actions
  mistakes. It's clean even in `--persona=pedantic`. Keep it that way.
- **Look for secrets**: gitleaks on the whole git history. If it finds one, revoke the secret first.
  Deleting the line doesn't help, it's in the history.
- **Static analysis**: Semgrep, with the Python, FastAPI and security-audit packs. The packs are
  downloaded on each run and can't be pinned, so a new rule can turn a PR red for no fault of yours.
  False positive? `# nosemgrep: <rule-id>` on the line, with the reason.
- **Build, test and scan the image**: builds it, runs a smoke test, scans it. Never pushes.

Two more run next to them, on public repos only, because GitHub charges for them on private ones:

- **CodeQL** (`codeql.yml`): follows data through the code, from the request to the database. On PRs, on
  main and on Mondays. Findings go to the Security tab.
- **Review new dependencies** (in `ci.yml`, PRs only): refuses a new dependency with a known vulnerability or
  a license that isn't on the list. License refused? Read it before adding it to the list.

The weekly scan exists because vulnerabilities get published whether you commit or not. When it's
red, GitHub emails whoever last edited the schedule. Heads-up: on a public repo, GitHub turns scheduled
workflows off after 60 days without activity. Turn it back on in the Actions tab.

## The image

There's no Dockerfile in the repo. On purpose. The image is something CI produces, the same
way every time, not something people build on their laptop with whatever they have lying around.

The recipe lives in `.github/actions/build-image/action.yml`, a composite action used by both the
checks and the release. It writes the Dockerfile to a temp folder, builds, smoke tests and scans.

What's in it:

- **Build stage**: Debian 13 slim + uv. uv installs the exact Python from `.python-version`
  (it checks the download's hash), drops the pip that comes with it, then
  `uv sync --locked --no-dev --no-editable`.
- **Runtime stage**: `gcr.io/distroless/cc-debian13:nonroot`. No shell, no package manager,
  no curl. glibc, our Python, our venv, alembic. Runs as uid 65532.
- Logs in JSON, Swagger off, SQLite in `/app/data` (a volume), healthcheck on `/health` done in Python.
- Every base image is pinned by digest.

Migrations run when the app starts, so there's nothing to do first:

```bash
docker run -d -p 8000:8000 -v api-data:/app/data <image>
```

On Kubernetes with SQLite, mount a persistent volume on `/app/data`, writable by uid 65532
(`fsGroup: 65532`). Without it, the data leaves with the pod. Several replicas? Postgres, and read
the fine print in "Database and migrations".

The smoke test (in the action) runs everything locked down: read-only disk, no Linux capabilities,
256 MB of memory. Same flags as in the README. It starts the container on an empty volume, checks
`/health` and `/ready`, creates an item, loads the Postgres driver, makes sure Swagger is off and waits for Docker's healthcheck to say `healthy`. The scan is Trivy:
HIGH and CRITICAL issues that have a fix fail the build.

**Building it locally anyway** (debugging, not shipping):

```bash
python3 -c "import yaml; a = yaml.safe_load(open('.github/actions/build-image/action.yml')); print(next(s for s in a['runs']['steps'] if s.get('id') == 'dockerfile')['run'])" > /tmp/write.sh
RUNNER_TEMP=/tmp GITHUB_OUTPUT=/dev/null bash /tmp/write.sh
docker build -f /tmp/Dockerfile -t f0rg3:local .
```

Build from a clean checkout, or the context drags your `.venv` along.

**Updating the base images**: Renovate opens a PR, CI builds, smoke tests and scans the result, you merge. The
commit is a `fix:`, so a new image ships with it.

## Supply chain

The boring idea behind all of it: nothing gets in without being pinned, checked or aged.

With uv (`[tool.uv]` in `pyproject.toml`):

- **`uv.lock` is the truth.** Every file has a hash. `--locked` everywhere: a stale lockfile fails
  the build instead of being fixed on the fly.
- **`exclude-newer = "7 days"`**: uv ignores anything uploaded in the last week. Malicious releases
  usually get caught and yanked within days. The lockfile stores it as a span, so it doesn't go
  stale as time passes. Side effect: right after a release, `uv add foo>=<that release>` won't
  resolve for a week. That's the deal.
- **`no-build = true`**: wheels only, so no random `setup.py` runs at install time. If a dependency
  ships only an sdist one day, you'll know, and you'll have to decide on purpose.
- **One index**, PyPI, declared explicitly. uv's first-index strategy means a package name we use
  can't be served from somewhere else.
- **`required-version`** pins uv itself. Same version in CI (`setup-uv`) and in the image.
- **`uv audit`** in CI checks the lockfile against known vulnerabilities (OSV). It's still a preview
  command, hence the `--preview-features audit-command` flag.
- **`.python-version`** has the exact patch version, so the image gets exactly that Python.

With GitHub Actions:

- Every action is pinned to a full commit SHA, with the version in a comment. In-repo actions use
  the `$/` syntax, which GitHub treats as pinned too.
- `permissions: {}` at the top of every workflow, then only what each job needs, with a comment
  saying why.
- Checkouts use `persist-credentials: false`, so the token doesn't hang around on disk.
- zizmor audits the workflows in CI. The gitleaks and Semgrep containers are pinned by digest.
  Keep the tag next to the digest: that's how Renovate knows what to look for.
- Dependabot updates uv dependencies and actions weekly, with a 7-day cooldown.
- pre-commit hooks are frozen on SHAs too.

Keeping it all fresh is Renovate's job (`.github/renovate.json5`): dependencies, actions, hooks, base images,
scanner containers, Python itself. PRs on Monday mornings, nothing younger than a week, nothing merged without you.
Tools that live in several files (uv, ruff, zizmor, gitleaks) move together in one PR.

Read the Python ones with extra care. Trivy scans packages, not the interpreter, so it won't tell you that your
Python has a hole in it. Staying on the latest patch is the only defense there.

For the image: pinned base digests, Trivy scan, SBOM and provenance from buildx, and a signed
build provenance attestation. GitHub only does attestations on public repos (or on Enterprise), so
the release skips that one while the repo is private. Check that an image really came from this repo's release workflow:

```bash
gh attestation verify oci://ghcr.io/<owner>/<repo>:<version> --owner <owner>
```

## Releases

release-please does it. You just have to write decent commit messages.

1. Commits on main follow [Conventional Commits](https://www.conventionalcommits.org/):
   `feat: ...` bumps the minor, `fix: ...` the patch, `feat!: ...` or a `BREAKING CHANGE:` footer
   the major (well, the minor while we're in 0.x). `docs:` bumps the patch too,
   because release-please puts docs in the changelog. `chore:`, `ci:`, `test:` and `build:` don't
   release anything on their own.
2. release-please keeps a release PR open with the version bump and the `CHANGELOG.md` entry.
3. Merge it. The checks run again on main. Green? It tags, creates the GitHub release and starts
   the `publish` job. Red? Nothing happens, no tag, no image.
4. `publish` pushes the image to GHCR without a tag, smoke tests and scans that exact digest, attests it,
   then puts the tags on it (`X.Y.Z`, `X.Y`, `latest`, `sha-...`). Nothing gets rebuilt in between:
   what was tested is what ships.

If `publish` fails, the GitHub release is there but the image isn't. Network hiccup: "Re-run failed
jobs". Actual problem: push a `fix:` and release the next version. And let a release finish before
merging something else, or the image may be built from the newer commit.

Config: `release-please-config.json` and `.release-please-manifest.json`. The version lives in
`pyproject.toml` only. The app reads it with `importlib.metadata`, and release-please also bumps it
in `uv.lock` (the `extra-files` entry). Without that, the next `uv sync --locked` fails.

Once, in the repo settings:

- Settings > Actions > General: allow GitHub Actions to create and approve pull requests.
- Settings > Rules > Rulesets > New ruleset > Import a ruleset: import both files from `.github/rulesets/`.
  `main.json` protects `main` (PR required, all the checks green, no force-push, no deletion) and `tags.json`
  the `v*` tags (no moving, no deleting). Yes, it applies to you too. That's the point. GitHub
  doesn't read that folder by itself: change a rule in the settings, and you export it there again.
- Settings > Advanced Security: secret scanning with push protection, Dependabot alerts, private
  vulnerability reporting. `SECURITY.md` sends people to that last one.
- Install the [Renovate app](https://github.com/apps/renovate), on this repo only. No app, no update PRs.
- Settings > Actions > General: require actions to be pinned to a full-length commit SHA. zizmor
  already checks ours, this one also covers the actions our actions use.
- Settings > Actions > General: require approval for all external contributors, so nobody runs code
  on your CI before you've read it.

Private repo on a free plan? Rulesets, private vulnerability reporting, secret scanning and the approval
for external contributors only exist on public repos. Do those the day it goes public, right after the
switch. Until then CodeQL, the dependency review and the attestation skip themselves.

CI on the release PR waits for you to click "Approve workflows to run", because a bot opened it. If
that gets old, give release-please a GitHub App token instead.

## CLAUDE.md

It's public and it's for everyone, so it only holds facts about the project: layout, conventions, gotchas.
Your own preferences (language, habits, anything personal) go in `CLAUDE.local.md`. Claude Code
reads that one too, and git ignores it.

## Writing style

The repo has a voice. Keep it.

- Everything is in English.
- Comments are short and spoken, like a chill colleague who explains things slowly because
  they're pretty sure you'll mess it up otherwise. With love.
- One joke per file, roughly. The comment must still be useful without it.
- API responses stay plain: `"Item not found"`, not a punchline. Clients have to parse them.
- No emojis, no marketing words, no comments that repeat the code.

## Starting a new project from here

**1. Make your copy and run the script.** You get all the files and none of the history.

```bash
gh repo create shiny --template gyunix/f0rg3 --private --clone
cd shiny
uv run new_project.py
```

It asks three questions. In a hurry, or in a script? `--name`, `--description` and `--author` skip them.
The name is lowercase letters and digits, no dash, no underscore: it's used for the package, the
command and the Swagger title, and that's the only kind that works everywhere. The GitHub repo can be called
something else.

What it does, so you don't have to trust it blindly:

- renames the package, the command and every mention of `f0rg3`;
- puts your description in `pyproject.toml`, the README, `CLAUDE.md` and Swagger;
- removes our changelog, our migrations and the parts of the docs about being a template;
- resets the version to 0.1.0, updates `uv.lock` and generates a first migration;
- adds your name to `LICENSE`. Ours stays, MIT asks for it;
- installs the hooks, then deletes itself and its test.

It doesn't commit or push. Something went wrong? It tells you how to go back.

**2. Read what's left.** `SECURITY.md` lists what's missing on purpose in *our* project. Make it true for yours.
Not meant to be shared? Then maybe MIT isn't your license either.

**3. Check, commit, push.**

```bash
git add -A && uv run pre-commit run --all-files && uv run pyright && uv run pytest
git commit -m "feat: first spark" -m "Release-As: 0.1.0"
git push
```

`Release-As` makes the first release 0.1.0. Without it, release-please thinks 0.1.0 is already out.

**4. The GitHub settings.** Files get copied, settings don't. See "Once, in the repo settings" above.

**5. Build your thing.** Copy the Item files for your first resource (README, "Add a resource"). Once you
don't need them as a cheat sheet anymore, delete them and generate a migration that drops the table.

## Improving this repo

Before adding something, ask: would I want this in every future project? If it's "only sometimes",
it probably belongs in a note here, not in the code.

Things that would make sense one day:

- **Auth**: an `OAuth2PasswordBearer` or API key dependency. Swagger gets an Authorize button for free.
- **arm64 images**: add `linux/arm64` to the build. Slow under emulation, so maybe a native runner.
- **Verify signatures at deploy time**: a policy in the cluster that only runs images with a valid
  attestation from this repo.
- **Slimmer image**: the standalone Python ships tkinter and friends we never use.

Things that were considered and turned down, so you don't have to think about them again:

- **Copier or cookiecutter templates**: with `{{ name }}` in every file, the template stops being an app you can
  run, test and scan. `new_project.py` renames a real one instead. Moved a section it edits? Its test tells you.
- **Writing to BigQuery from the API**: use Postgres for the API and replicate to BigQuery
  (`EXTERNAL_QUERY` to start, Datastream when it gets serious). The API never writes to two databases.
- **`create_all()` at startup**: it can't alter existing tables, so it works great until the day it ruins everything.
- **A Dockerfile in the repo**: the image is built by CI and only by CI. See "The image".
