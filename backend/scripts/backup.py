"""Back up and restore Watify's data.

    python scripts/backup.py backup  [--dest DIR] [--keep N]
    python scripts/backup.py verify  BACKUP_DIR
    python scripts/backup.py restore BACKUP_DIR --to DIR [--force]

`backup` is safe while the app is running: it uses SQLite's online backup, so it
copies a consistent snapshot even with sends in progress (a plain file copy of a
WAL database can be torn). The linked WhatsApp session lives in app.db (encrypted),
so one file covers contacts, history, keys, login and the session. The app secret
(WATIFY_APP_SECRET, in backend/.env) is NOT in the backup, on purpose: keep it
separately, and restore with the same one, or the saved WhatsApp session cannot be
decrypted and everyone is signed out.

`restore` writes into a folder you name and never over existing files unless you
pass --force. Stop the app first, restore, then start it with WATIFY_APP_DB
pointing at the restored app.db (or copy the files into place).

Exit codes: 0 ok, 1 failed or damaged backup, 2 refused to overwrite.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

PREFIX = "watify-"
FILES = ("app.db", "whatsapp.db")  # whatsapp.db is the old file-mode session, only if present


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _integrity(path: Path) -> bool:
    c = sqlite3.connect(str(path))
    try:
        return c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        c.close()


def _rows(path: Path) -> dict[str, int]:
    c = sqlite3.connect(str(path))
    try:
        names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        return {n: c.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
    finally:
        c.close()


def _snapshot(src: Path, dst: Path) -> None:
    s = sqlite3.connect(str(src), timeout=30)
    d = sqlite3.connect(str(dst))
    try:
        s.backup(d)
        d.execute("PRAGMA journal_mode=DELETE")  # one self-contained file
    finally:
        d.close()
        s.close()


def cmd_backup(args: argparse.Namespace) -> int:
    from app import __version__
    from app.settings import settings

    dest = Path(args.dest or os.environ.get("WATIFY_BACKUP_DIR") or "backups").resolve()
    dest.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    out = dest / f"{PREFIX}{stamp}"
    n = 1
    while out.exists():
        n += 1
        out = dest / f"{PREFIX}{stamp}-{n}"
    out.mkdir()
    sources = {"app.db": Path(settings.app_db), "whatsapp.db": Path(settings.whatsapp_db)}
    manifest: dict = {"created_at": datetime.now(timezone.utc).isoformat(), "version": __version__, "files": {}, "rows": {}}
    try:
        for name, src in sources.items():
            if not src.exists() or src.stat().st_size == 0:
                if name == "app.db":
                    raise FileNotFoundError(f"no database at {src.name}; is WATIFY_APP_DB right?")
                continue
            target = out / name
            _snapshot(src, target)
            if not _integrity(target):
                raise RuntimeError(f"{name}: the copy failed its integrity check")
            manifest["files"][name] = {"bytes": target.stat().st_size, "sha256": _sha256(target)}
            if name == "app.db":
                manifest["rows"] = _rows(target)
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    except Exception as e:  # noqa: BLE001
        shutil.rmtree(out, ignore_errors=True)  # never leave a half backup that looks real
        print(f"backup failed: {e}", file=sys.stderr)
        return 1
    if os.name == "posix":
        os.chmod(out, 0o700)
        for f in out.iterdir():
            os.chmod(f, 0o600)
    if args.keep:
        old = sorted(d for d in dest.iterdir() if d.is_dir() and d.name.startswith(PREFIX))
        for d in old[: max(0, len(old) - args.keep)]:
            shutil.rmtree(d, ignore_errors=True)
    print(out)
    return 0


def _verify(folder: Path) -> str | None:
    """None when the backup is sound, otherwise why not."""
    mf = folder / "manifest.json"
    if not mf.exists():
        return "manifest.json is missing"
    try:
        manifest = json.loads(mf.read_text(encoding="utf-8"))
    except ValueError:
        return "manifest.json is damaged"
    files = manifest.get("files") or {}
    if "app.db" not in files:
        return "the backup has no app.db"
    for name, meta in files.items():
        p = folder / name
        if not p.exists():
            return f"{name} is missing"
        if p.stat().st_size != meta["bytes"] or _sha256(p) != meta["sha256"]:
            return f"{name} does not match its checksum (damaged or edited)"
        if not _integrity(p):
            return f"{name} fails the SQLite integrity check"
    return None


def cmd_verify(args: argparse.Namespace) -> int:
    why = _verify(Path(args.backup))
    if why:
        print(f"backup is NOT good: {why}", file=sys.stderr)
        return 1
    print("backup is good")
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    folder, target = Path(args.backup), Path(args.to)
    why = _verify(folder)
    if why:
        print(f"refusing to restore: {why}", file=sys.stderr)
        return 1
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    clash = [n for n in manifest["files"] if (target / n).exists()]
    if clash and not args.force:
        print(f"refusing to overwrite {', '.join(clash)} in {target} (use --force, with the app stopped)", file=sys.stderr)
        return 2
    target.mkdir(parents=True, exist_ok=True)
    for name in manifest["files"]:
        tmp = target / (name + ".restoring")
        shutil.copyfile(folder / name, tmp)
        for ext in ("-wal", "-shm"):  # leftovers of an older database would corrupt the restored one
            (target / (name + ext)).unlink(missing_ok=True)
        os.replace(tmp, target / name)
    print(f"restored {', '.join(manifest['files'])} to {target}")
    print(f"start the app with WATIFY_APP_DB={target / 'app.db'} and the SAME WATIFY_APP_SECRET as before")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--dest")
    b.add_argument("--keep", type=int, default=0, help="keep only the newest N backups in dest (0 = keep all)")
    b.set_defaults(fn=cmd_backup)
    v = sub.add_parser("verify")
    v.add_argument("backup")
    v.set_defaults(fn=cmd_verify)
    r = sub.add_parser("restore")
    r.add_argument("backup")
    r.add_argument("--to", required=True)
    r.add_argument("--force", action="store_true")
    r.set_defaults(fn=cmd_restore)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
