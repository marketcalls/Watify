"""Make a release: set one version number everywhere and close the changelog's [Unreleased] section.

    python scripts/bump_version.py 0.2.0            do it
    python scripts/bump_version.py 0.2.0 --dry-run  show what would change, change nothing

It sets the version in backend/app/__init__.py, backend/pyproject.toml, backend/uv.lock, frontend/package.json and
frontend/package-lock.json, then turns the changelog's `## [Unreleased]` text into `## [0.2.0] - <today>` and leaves a
fresh empty `[Unreleased]` above it. It does not commit or tag; it prints the commands.
"""

import json
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8").replace("\r\n", "\n")


def _write(p: Path, text: str, like: str) -> None:
    raw = p.read_bytes()
    if b"\r\n" in raw:
        text = text.replace("\n", "\r\n")
    p.write_bytes(text.encode("utf-8"))


def current_version(root: Path = ROOT) -> str:
    m = re.search(r'__version__ = "([^"]+)"', _read(root / "backend/app/__init__.py"))
    if not m:
        raise SystemExit("cannot find __version__ in backend/app/__init__.py")
    return m.group(1)


def bump(new: str, root: Path = ROOT, today: str | None = None, dry_run: bool = False) -> list[str]:
    """Return the list of files changed (or that would be). Raises SystemExit with a plain message on a problem."""
    if not SEMVER.match(new):
        raise SystemExit(f"'{new}' is not a version like 1.2.3")
    old = current_version(root)
    if new == old:
        raise SystemExit(f"already at {old}")
    changelog = root / "CHANGELOG.md"
    log = _read(changelog)
    m = re.search(r"^## \[Unreleased\]\n(.*?)(?=^## \[)", log, re.M | re.S)
    if not m:
        raise SystemExit("CHANGELOG.md needs a '## [Unreleased]' section followed by the previous release")
    body = m.group(1).strip()
    if not body or body.lower() == "nothing yet.":
        raise SystemExit("the [Unreleased] section of CHANGELOG.md is empty: write what changed first")
    if re.search(rf"^## \[{re.escape(new)}\]", log, re.M):
        raise SystemExit(f"CHANGELOG.md already has a section for {new}")

    edits: dict[Path, str] = {}
    p = root / "backend/app/__init__.py"
    edits[p] = _read(p).replace(f'__version__ = "{old}"', f'__version__ = "{new}"', 1)
    p = root / "backend/pyproject.toml"
    edits[p] = re.sub(rf'^version = "{re.escape(old)}"', f'version = "{new}"', _read(p), count=1, flags=re.M)
    p = root / "backend/uv.lock"
    if p.exists():
        edits[p] = re.sub(
            rf'(name = "watify-backend"\nversion = )"{re.escape(old)}"', rf'\1"{new}"', _read(p), count=1
        )
    p = root / "frontend/package.json"
    edits[p] = _read(p).replace(f'"version": "{old}"', f'"version": "{new}"', 1)
    p = root / "frontend/package-lock.json"
    if p.exists():
        edits[p] = _read(p).replace(f'"version": "{old}"', f'"version": "{new}"', 2)
    when = today or date.today().isoformat()
    edits[changelog] = log.replace(
        m.group(0), f"## [Unreleased]\n\nNothing yet.\n\n## [{new}] - {when}\n\n{body}\n\n", 1
    )

    changed = []
    for path, text in edits.items():
        if text == _read(path):
            raise SystemExit(f"{path.relative_to(root)} did not change; is its version {old}?")
        changed.append(str(path.relative_to(root)).replace("\\", "/"))
        if not dry_run:
            _write(path, text, "")
    for path in (root / "frontend/package.json", root / "frontend/package-lock.json"):
        if path.exists() and not dry_run:
            json.loads(_read(path))  # still valid JSON
    return changed


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    dry = "--dry-run" in argv
    if len(args) != 1:
        print(__doc__)
        return 2
    old = current_version()
    files = bump(args[0], dry_run=dry)
    verb = "would change" if dry else "changed"
    print(f"{old} -> {args[0]}  ({verb}:)")
    for f in files:
        print(f"  {f}")
    if not dry:
        v = args[0]
        print(
            f"\nNext:\n  cd backend && uv run pytest -q          (checks the versions agree)\n"
            f"  git add -A && git commit -m \"Release v{v}\"\n"
            f"  git tag -a v{v} -m \"Watify {v}\"\n"
            f"  git push <remote> <branch> v{v}\n"
            f"To go back later on a server:  sudo install/rollback.sh v{old}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
