"""scripts/bump_version.py on a throwaway copy of the version files; never touches the real ones."""
import importlib.util
import json
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "bump_version", Path(__file__).resolve().parents[2] / "scripts" / "bump_version.py"
)
bv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bv)


def _tree(root: Path, unreleased="- Something new.\n"):
    (root / "backend/app").mkdir(parents=True)
    (root / "frontend").mkdir()
    (root / "backend/app/__init__.py").write_text('__version__ = "0.1.0"\n')
    (root / "backend/pyproject.toml").write_text('[project]\nname = "x"\nversion = "0.1.0"\n')
    (root / "backend/uv.lock").write_text('[[package]]\nname = "watify-backend"\nversion = "0.1.0"\n')
    (root / "frontend/package.json").write_text(json.dumps({"name": "f", "version": "0.1.0"}))
    (root / "frontend/package-lock.json").write_text(
        json.dumps({"name": "f", "version": "0.1.0", "packages": {"": {"version": "0.1.0"}}})
    )
    (root / "CHANGELOG.md").write_text(f"# Changelog\n\n## [Unreleased]\n\n{unreleased}\n## [0.1.0] - 2026-01-01\n\nFirst.\n")


def test_bump_changes_every_file_and_closes_the_changelog(tmp_path):
    _tree(tmp_path)
    changed = bv.bump("0.2.0", tmp_path, today="2026-02-02")
    assert len(changed) == 6
    assert bv.current_version(tmp_path) == "0.2.0"
    assert 'version = "0.2.0"' in (tmp_path / "backend/pyproject.toml").read_text()
    assert 'name = "watify-backend"\nversion = "0.2.0"' in (tmp_path / "backend/uv.lock").read_text()
    assert json.loads((tmp_path / "frontend/package-lock.json").read_text())["packages"][""]["version"] == "0.2.0"
    log = (tmp_path / "CHANGELOG.md").read_text()
    assert "## [Unreleased]\n\nNothing yet." in log
    assert "## [0.2.0] - 2026-02-02\n\n- Something new." in log
    assert "## [0.1.0] - 2026-01-01" in log


def test_dry_run_changes_nothing(tmp_path):
    _tree(tmp_path)
    assert bv.bump("0.2.0", tmp_path, dry_run=True)
    assert bv.current_version(tmp_path) == "0.1.0"


@pytest.mark.parametrize("bad", ["1.2", "v1.2.3", "abc", "0.1.0"])
def test_refuses_a_bad_or_same_version(tmp_path, bad):
    _tree(tmp_path)
    with pytest.raises(SystemExit):
        bv.bump(bad, tmp_path)


def test_refuses_an_empty_changelog(tmp_path):
    _tree(tmp_path, unreleased="Nothing yet.\n")
    with pytest.raises(SystemExit):
        bv.bump("0.2.0", tmp_path)
