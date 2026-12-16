"""Keeps docs/API.md honest. Fails (exit 1) when:
  - a route a key may call (it declares a scope) is missing from the endpoint table, or listed with a different scope;
  - the table lists a route that does not exist;
  - a website-only route that is documented is not marked "website only";
  - a scope in the permissions table does not exist in the code, or a code scope is missing from the table.

Run from backend/:  uv run python scripts/check_api_docs.py
Needs no database or network (it only imports the app to read its routes).
"""
import os
import re
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
tmp = tempfile.mkdtemp(prefix="watify_docs_")
os.environ.update(WATIFY_APP_DB=os.path.join(tmp, "a.db"), WATIFY_WHATSAPP_DB=os.path.join(tmp, "w.db"),
                  WATIFY_LOG_FILE=os.path.join(tmp, "l.txt"), WATIFY_WA_AUTO_CONNECT="false")

from fastapi.routing import APIRoute  # noqa: E402

from app.main import app  # noqa: E402
from app.scopes import SCOPES  # noqa: E402

DOC = (BACKEND.parent / "docs" / "API.md").read_text(encoding="utf-8")
norm = lambda p: re.sub(r"\{[^}]+\}", "{}", p)  # noqa: E731

# what the code says
code = {}  # (METHOD, path) -> scope | None
def _api_routes(routes):
    # Newer FastAPI keeps one wrapper per include_router() call in app.routes.
    for r in routes:
        inner = getattr(r, "original_router", None)
        if inner is not None:
            yield from _api_routes(inner.routes)
        else:
            yield r


for r in _api_routes(app.routes):
    if not isinstance(r, APIRoute) or not r.path.startswith("/api/"):
        continue
    scopes = [d.dependency.required_scope for d in r.dependencies if hasattr(d.dependency, "required_scope")]
    for m in r.methods - {"HEAD", "OPTIONS"}:
        code[(m, norm(r.path))] = scopes[0] if scopes else None

# what the docs say: rows of the endpoint table  | `METHOD /api/path` | scope | text |
doc = {}
for line in DOC.splitlines():
    m = re.match(r"\|\s*`(GET|POST|PUT|PATCH|DELETE) (/api/[^`]*)`\s*\|\s*([^|]*?)\s*\|(.*)\|\s*$", line)
    if m:
        doc[(m.group(1), norm(m.group(2)))] = (m.group(3).strip("` "), m.group(4))

problems = []
for key, scope in sorted(code.items()):
    if scope is not None and key not in doc:
        problems.append(f"not documented: {key[0]} {key[1]} (scope {scope})")
    elif scope is not None:
        said = doc[key][0]
        want = "any key" if scope == "*" else scope
        if said != want:
            problems.append(f"{key[0]} {key[1]}: docs say scope '{said}', code says '{want}'")
for key, (said, text) in sorted(doc.items()):
    if key not in code:
        problems.append(f"documented but missing in code: {key[0]} {key[1]}")
    elif code[key] is None and said not in ("none", "website only"):
        problems.append(f"{key[0]} {key[1]} is website-only in code but docs say '{said}'")
    elif code[key] is None and said == "website only" and key[1] == "/api/health":
        problems.append("/api/health should say 'none'")

# permissions table
doc_scopes = set(re.findall(r"^\|\s*`([a-z]+:[a-z]+)`\s*\|", DOC, re.M))
for s in sorted(set(SCOPES) - doc_scopes):
    problems.append(f"scope in code but not in the permissions table: {s}")
for s in sorted(doc_scopes - set(SCOPES)):
    problems.append(f"scope in the permissions table but not in code: {s}")

n_code = sum(1 for v in code.values() if v is not None)
print(f"{n_code} key-callable routes, {len(doc)} documented rows, {len(doc_scopes)} documented scopes")
for p in problems:
    print("PROBLEM:", p)
print("API docs match the code" if not problems else f"{len(problems)} problem(s)")
sys.exit(1 if problems else 0)
