import runpy
import shutil
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent

# It's a script at the root, not a package, so we load it like one.
script = runpy.run_path(str(ROOT / "new_project.py"))


@pytest.fixture
def new_project(tmp_path: Path) -> Path:
    files = script["project_files"](ROOT)
    for file in files:
        (tmp_path / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / file, tmp_path / file)

    project = script["Project"]("shiny", "Keeps track of shiny things.", "Mal", "serenity/shiny")
    script["personalize"](tmp_path, files, project)
    return tmp_path


def test_nothing_of_the_template_is_left(new_project: Path) -> None:
    # Moved a heading the script relies on? Added a file with the name spelled in a
    # new way? This is where you find out, not in someone's brand new project.
    for path in new_project.rglob("*"):
        assert "f0rg3" not in path.name
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            assert "f0rg3" not in text, path
            assert "new_project" not in text, path
            assert "reference repo" not in text, path

    assert not (new_project / "CHANGELOG.md").exists()
    assert not list((new_project / "alembic" / "versions").glob("*.py"))


def test_the_answers_land_in_the_right_places(new_project: Path) -> None:
    def read(file: str) -> str:
        return (new_project / file).read_text(encoding="utf-8")

    project = tomllib.loads(read("pyproject.toml"))["project"]
    assert project["name"] == "shiny"
    assert project["version"] == "0.1.0"
    assert project["description"] == "Keeps track of shiny things."
    assert project["scripts"] == {"shiny": "shiny.main:main"}

    assert read("README.md").startswith("# shiny\n\nKeeps track of shiny things.\n\n## Run it")
    assert 'DESCRIPTION = """\nKeeps track of shiny things.\n\n## House rules' in read(
        "src/shiny/api/app.py"
    )
    assert "github.com/serenity/shiny/security" in read("SECURITY.md")
    # Both names: yours, and the one the MIT license says you have to keep.
    assert " Mal\nCopyright (c) 2026 gyunix\n" in read("LICENSE")


@pytest.mark.parametrize(
    "name", ["", "Shiny", "my-api", "my_api", "3man", "test", "tests", "class", "fastapi"]
)
def test_names_that_would_break_later_are_refused(name: str) -> None:
    with pytest.raises(script["SetupError"]):
        script["check_name"](name, ROOT)


@pytest.mark.parametrize("text", ["", "  ", 'say "hi"', "back\\slash", "two\nlines"])
def test_text_that_would_break_the_files_is_refused(text: str) -> None:
    with pytest.raises(script["SetupError"]):
        script["check_text"](text)
