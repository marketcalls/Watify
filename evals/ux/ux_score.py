"""Score a UX suite run: ux_score.py LINES_FILE OUT_JSON [BASELINE_JSON]
LINES_FILE holds one line per check as printed by the suite:  ID TIER RESULT | actual
Descriptions are read from ux_suite.js. Weights M=3 S=2 C=1; PASS 1, PARTIAL .5, FAIL 0."""
import json, re, sys
src = open(__import__("os").path.join(__import__("os").path.dirname(__import__("os").path.abspath(__file__)), "ux_suite.js"), encoding="utf-8").read()
desc = {m.group(1): m.group(3) for m in re.finditer(r"rec\('([A-Z]-\d\d)', '([MSC])', '((?:[^'\\]|\\.)*)'", src)}
rows = []
for line in open(sys.argv[1], encoding="utf-8"):
    m = re.match(r"([A-Z]-\d\d) ([MSC]) (PASS|PARTIAL|FAIL) \| ?(.*)", line.strip())
    if m:
        rows.append(dict(id=m[1], tier=m[2], result=m[3], desc=desc.get(m[1], "").replace("\\'", "'"), actual=m[4]))
W = {"M": 3, "S": 2, "C": 1}; V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
tot = sum(W[r["tier"]] for r in rows); got = sum(W[r["tier"]] * V[r["result"]] for r in rows)
passed = sum(r["result"] == "PASS" for r in rows)
must = [r["id"] for r in rows if r["tier"] == "M" and r["result"] != "PASS"]
json.dump(dict(checks=rows, weighted=round(100 * got / tot), passed=passed, total=len(rows), must_fails=must), open(sys.argv[2], "w", encoding="utf-8"), indent=1)
print(f"{passed}/{len(rows)} pass, weighted {round(100 * got / tot)}%, must-fails {must}")
if len(sys.argv) > 3:
    base = {r["id"]: r["result"] for r in json.load(open(sys.argv[3], encoding="utf-8"))["checks"]}
    for r in rows:
        b = base.get(r["id"])
        if b != r["result"]:
            print(f"  {r['id']} {b} -> {r['result']}")
    reg = [r["id"] for r in rows if V[r["result"]] < V.get(base.get(r["id"], "FAIL"), 0)]
    print("regressions:", reg or "none")
