"""The version number is written in four files and must agree; each release needs a changelog entry."""
import json
import re
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[2]


def test_version_is_the_same_everywhere():
    pyproject = (ROOT / "backend" / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(rf'^version = "{re.escape(__version__)}"', pyproject, re.M)
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert pkg["version"] == __version__
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    assert lock["version"] == __version__ and lock["packages"][""]["version"] == __version__
    uvlock = (ROOT / "backend" / "uv.lock").read_text(encoding="utf-8")
    assert re.search(rf'name = "watify-backend"\r?\nversion = "{re.escape(__version__)}"', uvlock)


def test_changelog_has_an_entry_for_this_version():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(__version__)}\]", text, re.M), f"add a '## [{__version__}]' section to CHANGELOG.md"
