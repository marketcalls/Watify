"""Privacy tools from the command line (same code as the website routes).

    python scripts/privacy.py export --out watify-export.json
    python scripts/privacy.py erase  +919876543210 --yes
    python scripts/privacy.py purge  --days 90

Works on the database named by WATIFY_APP_DB, with the app running or stopped.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--out", required=True)
    r = sub.add_parser("erase"); r.add_argument("phone"); r.add_argument("--yes", action="store_true")
    p = sub.add_parser("purge"); p.add_argument("--days", type=int, required=True)
    a = ap.parse_args()
    from app import privacy
    if a.cmd == "export":
        with open(a.out, "w", encoding="utf-8") as f:
            for chunk in privacy.export_chunks():
                f.write(chunk)
        print(f"wrote {a.out}")
    elif a.cmd == "erase":
        if not a.yes:
            print("erasing cannot be undone: add --yes", file=sys.stderr)
            return 2
        print(privacy.erase_phone(a.phone))
    else:
        print(privacy.purge(a.days))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
