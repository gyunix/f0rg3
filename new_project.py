# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Turns a fresh copy of this template into your project: `uv run new_project.py`.

Three questions, then it renames everything, resets the history we left behind and
deletes itself. Run it once, right after "Use this template".
"""

import argparse
import keyword
import os
import re
import subprocess
import sys
import tempfile
import textwrap
import tomllib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

TEMPLATE = "f0rg3"
TEMPLATE_REPO = "gyunix/f0rg3"
FIRST_VERSION = "0.1.0"

# Ours, not yours: the changelog, the migrations, and this script with its test.
LEFT_BEHIND = ("CHANGELOG.md", "new_project.py", "tests/test_new_project.py")


class SetupError(Exception):
    """Something to tell the user, without a traceback in their face."""


@dataclass(frozen=True)
class Project:
    name: str
    description: str
    author: str
    repo: str  # owner/name on GitHub


# --- Checking the answers ---


def check_name(name: str, root: Path) -> str:
    # One name for the package, the command and the image. This is the only
    # spelling all three accept.
    if not re.fullmatch(r"[a-z][a-z0-9]{0,29}", name):
        raise SetupError("Lowercase letters and digits, starting with a letter, 30 max.")
    # A package called `test` or `fastapi` hides the real one, and the error you get
    # then says nothing useful. Ask anyone who ever named a file random.py.
    lock = tomllib.loads((root / "uv.lock").read_text(encoding="utf-8"))
    taken = {package["name"] for package in lock["package"]} - {TEMPLATE}
    if keyword.iskeyword(name) or name in sys.stdlib_module_names | taken | {"test", "tests"}:
        raise SetupError(f"`{name}` is already the name of something in Python. Pick another one.")
    return name


def check_text(text: str) -> str:
    # It ends up in TOML and in a Python string. Banning two characters beats escaping them twice.
    text = text.strip().replace("\N{RIGHT SINGLE QUOTATION MARK}", "'")
    if not text or not text.isprintable() or '"' in text or "\\" in text:
        raise SetupError("One line, not empty, no double quotes, no backslashes.")
    return text


# --- Changing the files ---


def swap(text: str, old: str, new: str) -> str:
    """Like str.replace, but complains when there's nothing to replace."""
    if old not in text:
        raise SetupError(
            f"Expected to find {old!r} and didn't. The template and the script drifted."
        )
    return text.replace(old, new)


def swap_section(text: str, heading: str, new: str) -> str:
    """Replaces a whole `## Section`, up to the next one or the end of the file."""
    before, found, rest = text.partition(f"## {heading}\n")
    if not found:
        raise SetupError(f"No section called {heading!r}. The template and the script drifted.")
    _, next_heading, after = rest.partition("\n## ")
    return before + new + (next_heading.lstrip("\n") + after if next_heading else "")


def drop_lines(text: str, word: str) -> str:
    return "".join(line for line in text.splitlines(keepends=True) if word not in line)


def edits(project: Project) -> dict[str, Callable[[str], str]]:
    """What changes in which file, on top of the rename."""

    def pyproject(text: str) -> str:
        text = re.sub(r"(?m)^version = .*$", f'version = "{FIRST_VERSION}"', text, count=1)
        text = re.sub(
            r"(?m)^description = .*$", lambda _: f'description = "{project.description}"', text
        )
        return swap(text, ', "new_project.py"]', "]")

    def app(text: str) -> str:
        start, end = 'DESCRIPTION = """\n', "\n## House rules"
        _, _, rest = swap(text, start, start).partition(start)
        intro, _, _ = swap(rest, end, end).partition(end)
        return text.replace(intro, textwrap.fill(project.description, width=100) + "\n", 1)

    def readme(text: str) -> str:
        _, found, rest = text.partition("## Run it")
        if not found:
            raise SetupError(
                "README.md has no 'Run it' section. The template and the script drifted."
            )
        text = f"# {project.name}\n\n{project.description}\n\n{found}{rest}"
        text = swap_section(text, "Start a new project from this", "")
        return swap_section(text, "License", "## License\n\nMIT, see `LICENSE`.\n")

    def developer(text: str) -> str:
        text = swap_section(text, "The idea", "")
        text = swap_section(text, "Starting a new project from here", "")
        return swap_section(text, "Improving this repo", "").rstrip() + "\n"

    def claude(text: str) -> str:
        about = f"## What this repo is\n\n`{project.name}`: {project.description}\n\n"
        return drop_lines(swap_section(text, "What this repo is", about), "new_project")

    def security(text: str) -> str:
        text = swap(text, TEMPLATE_REPO.replace(TEMPLATE, project.name), project.repo)
        return swap(
            text,
            "This is an example API to copy from, and some things are missing on purpose:",
            "Some things are missing on purpose:",
        )

    def license_(text: str) -> str:
        # Your name goes on top, the original line stays. That's the one thing MIT asks for.
        original = re.search(r"(?m)^Copyright .*$", text)
        if original is None:
            raise SetupError("LICENSE has no copyright line. The template and the script drifted.")
        if original[0].endswith(f" {project.author}"):
            return text
        yours = f"Copyright (c) {date.today().year} {project.author}\n"
        return text[: original.start()] + yours + text[original.start() :]

    return {
        "pyproject.toml": pyproject,
        "src/f0rg3/api/app.py": app,
        "README.md": readme,
        "DEVELOPER.md": developer,
        "CLAUDE.md": claude,
        "SECURITY.md": security,
        "LICENSE": license_,
        ".release-please-manifest.json": lambda _: f'{{".":"{FIRST_VERSION}"}}\n',
    }


def personalize(root: Path, files: Iterable[str], project: Project) -> None:
    """Rewrites the files. No network, no git, no uv."""
    special = edits(project)
    removed: list[Path] = []
    rewritten: dict[Path, str] = {}

    # Work everything out first, write second. If something is off, nothing has changed yet.
    for file in files:
        path = root / file
        if file in LEFT_BEHIND or re.fullmatch(r"alembic/versions/.*\.py", file):
            removed.append(path)
            continue
        text = path.read_text(encoding="utf-8")
        # Rename first, so your own answers don't get renamed along with the rest.
        changed = text.replace(TEMPLATE, project.name)
        if file in special:
            changed = special[file](changed)
        if changed != text:
            rewritten[path] = changed

    for path, text in rewritten.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    for path in removed:
        path.unlink()
    (root / "src" / TEMPLATE).rename(root / "src" / project.name)


# --- Talking to git, uv and you ---


def run(*command: str, root: Path, quiet: bool = False, **env: str) -> str:
    # uv puts us in a throwaway venv and says so in VIRTUAL_ENV. The project has its own.
    inherited = {key: value for key, value in os.environ.items() if key != "VIRTUAL_ENV"}
    if not quiet:
        print(f"  $ {' '.join(command)}", flush=True)
    result = subprocess.run(  # noqa: S603  (a list, no shell, and only commands from this file)
        command,
        cwd=root,
        env=inherited | env,
        check=False,
        text=True,
        encoding="utf-8",
        stdout=subprocess.PIPE if quiet else None,
        stderr=subprocess.DEVNULL if quiet else None,
    )
    if result.returncode != 0 and not quiet:
        raise SetupError(f"`{' '.join(command)}` failed, the reason is right above.")
    return (result.stdout or "").strip()


def project_files(root: Path) -> list[str]:
    listed = run("git", "ls-files", "-z", "-co", "--exclude-standard", root=root, quiet=True).split(
        "\0"
    )
    return [file for file in listed if file and (root / file).is_file()]


def github_repo(root: Path) -> str | None:
    url = run("git", "remote", "get-url", "origin", root=root, quiet=True)
    match = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?/?$", url)
    return match[1] if match else None


def ask(question: str, default: str, check: Callable[[str], str]) -> str:
    while True:
        answer = input(f"{question} [{default}]: " if default else f"{question}: ").strip()
        try:
            return check(answer or default)
        except SetupError as error:
            print(f"  {error}")


def suggest_name(root: Path, repo: str | None) -> str:
    # my-shiny-api becomes myshinyapi. Not pretty, but it's only a suggestion.
    name = re.sub(r"[^a-z0-9]", "", (repo or root.name).rsplit("/", 1)[-1].lower())
    try:
        return check_name(name, root)
    except SetupError:
        return ""


def install(root: Path) -> None:
    run("uv", "lock", root=root)
    run("uv", "sync", "--locked", root=root)
    # On an empty throwaway database. Yours may not exist yet, or may still have our tables in it.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        url = f"sqlite:///{(Path(folder) / 'empty.db').as_posix()}"
        command = ("uv", "run", "alembic", "revision", "--autogenerate", "-m", "first tables")
        run(*command, root=root, APP_DB_URL=url)
    # The new name sorts and wraps differently. Let ruff have its way now, not in your first commit.
    run("uv", "run", "ruff", "check", "--fix", "--quiet", ".", root=root)
    run("uv", "run", "ruff", "format", "--quiet", ".", root=root)
    run("uv", "run", "pre-commit", "install", root=root)


def main() -> None:
    parser = argparse.ArgumentParser(description="Turn this template into your project.")
    parser.add_argument("--name", help="package, command and image name, like `shiny`")
    parser.add_argument("--description", help="one line about what it does")
    parser.add_argument("--author", help="who goes in the LICENSE")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent
    if not (root / ".git").exists():
        raise SetupError("This isn't a git repo. Run `git init`, commit everything, try again.")
    repo = github_repo(root)
    if repo and repo.lower() == TEMPLATE_REPO:
        raise SetupError(
            "This is the template itself, not a copy. Make yours first:\n"
            f"  gh repo create shiny --template {TEMPLATE_REPO} --private --clone"
        )
    # On a clean tree, `git reset` undoes all of this. On a dirty one, it takes your work with it.
    if run("git", "status", "--porcelain", root=root, quiet=True):
        raise SetupError("You have uncommitted changes. Commit or stash them first.")

    name = (
        check_name(args.name, root)
        if args.name
        else ask("Name", suggest_name(root, repo), lambda answer: check_name(answer, root))
    )
    description = (
        check_text(args.description)
        if args.description
        else ask("What does it do?", "A small API.", check_text)
    )
    author = (
        check_text(args.author)
        if args.author
        else ask(
            "Who goes in the LICENSE?",
            run("git", "config", "user.name", root=root, quiet=True),
            check_text,
        )
    )
    project = Project(name, description, author, repo or f"OWNER/{name}")

    personalize(root, project_files(root), project)
    try:
        install(root)
    except (SetupError, KeyboardInterrupt) as error:
        raise SetupError(
            f"{error or 'Stopped halfway.'}\n"
            "To start over: git reset --hard && git clean -fd && uv run new_project.py"
        ) from error

    print(f"""
Done. This is {name} now, and this script is gone.

Try it:
  uv run alembic upgrade head
  uv run {name}

Happy? Ship it:
  git add -A
  git commit -m "feat: first spark" -m "Release-As: {FIRST_VERSION}"
  git push

Then the GitHub settings, they don't come with the files: DEVELOPER.md, "Releases".""")
    if repo is None:
        print("\nNo GitHub remote yet, so replace OWNER in SECURITY.md once you have one.")


if __name__ == "__main__":
    try:
        main()
    except SetupError as error:
        sys.exit(f"\n{error}")
    except KeyboardInterrupt, EOFError:
        sys.exit("\nNothing changed. See you.")
