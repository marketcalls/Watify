"""Truthful-status and resend-to-failed eval, against a throwaway backend with a fake WhatsApp layer.

usage: status_resend_eval.py PASS PORT APP_DB LOGFILE HEALFILE STATE_JSON OUT_JSON
  PASS main   : all HTTP scenarios; seeds a 'running' job and legacy rows for the restart check
  PASS after  : after the runner restarted the backend: recovery and migration checks
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. No real message is ever sent.
"""
import concurrent.futures as cf, json, os, re, sqlite3, sys, time, urllib.error, urllib.request, http.cookiejar as cj

pass_, port, appdb, logfile, healfile, statef, out = sys.argv[1:8]
base = f"http://127.0.0.1:{port}"
PW = "Throwaway-" + "x9Qm2" + "-pass-77"
XHR = {"X-Requested-With": "XMLHttpRequest"}
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
jar = cj.CookieJar()
results = []


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:200]))
    print(f"{cid:5s} {tier} {r:7s} {desc}  | {str(actual)[:110]}", flush=True)


def call(method, path, body=None, headers=None, use_jar=True):
    op = urllib.request.build_opener(*( [urllib.request.HTTPCookieProcessor(jar)] if use_jar else [] ))
    r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with op.open(r, timeout=60) as x:
            raw = x.read()
            return x.status, (json.loads(raw) if raw else None), dict((k.lower(), v) for k, v in x.headers.items())
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw), dict((k.lower(), v) for k, v in e.headers.items())
        except Exception:
            return e.code, raw, {}
    except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
        return 0, str(e), {}


web = lambda m, p, b=None: call(m, p, b, XHR)  # noqa: E731
sentlog = lambda: [json.loads(l) for l in open(logfile, encoding="utf-8")] if os.path.exists(logfile) else []  # noqa: E731
accepted_to = lambda: ["+" + p.lstrip("+") for p, t, o in sentlog() if o == "accepted"]  # noqa: E731


def login():
    web("POST", "/api/auth/register", {"username": "statusowner", "password": PW})
    st = web("POST", "/api/auth/login", {"username": "statusowner", "password": PW})[0]
    assert st == 200, st


def wait_done(jid, timeout=90):
    if jid is None:
        return {}
    end = time.time() + timeout
    while time.time() < end:
        st, j, _ = web("GET", f"/api/jobs/{jid}")
        if st == 200 and j["status"] in ("completed", "failed", "cancelled", "missed"):
            return j
        time.sleep(0.5)
    return web("GET", f"/api/jobs/{jid}")[1]


def mkgroup(name, people):
    gid = web("POST", "/api/groups", {"name": name})[1]["id"]
    cids = [web("POST", f"/api/groups/{gid}/contacts", {"name": n, "phone": p})[1]["id"] for n, p in people]
    return gid, cids


def send(gid, msg, delay=1):
    st, j, _ = web("POST", "/api/send", {"group_id": gid, "message": msg, "schedule": "now", "min_delay_s": delay, "max_delay_s": delay})
    assert st == 201, (st, j)
    return j["id"]


def by_name(d):
    return {a["contact_name"]: a for a in d["attempts"]}


def get(o, *ks, default=None):
    for k in ks:
        if not isinstance(o, dict) or k not in o:
            return default
        o = o[k]
    return o


con = lambda: sqlite3.connect(appdb)  # noqa: E731

if pass_ == "main":
    login()
    A, B, C, D = "+919800000001", "+919800000002", "+919800009999", "+919800008888"
    # ----- one mixed job: 2 accepted, 1 refused, 1 timed out
    g1, _ = mkgroup("Mixed", [("Asha", A), ("Bala", B), ("Chitra", C), ("Dev", D)])
    j1 = send(g1, "mixed promo")
    d1 = wait_done(j1)
    at = by_name(d1)
    co = d1["counts"]
    rec("T-01", "M", "a send that timed out (may still arrive) is not reported as a plain failure: it has its own state", get(at, "Dev", "status") == "unconfirmed", get(at, "Dev", "status"))
    rec("T-02", "M", "a refused send is 'failed' and says why in plain words", get(at, "Chitra", "status") == "failed" and "reject" in (get(at, "Chitra", "error") or "").lower(), (get(at, "Chitra", "status"), get(at, "Chitra", "error")))
    parts = [co.get(k, 0) for k in ("pending", "sent", "failed", "skipped", "unconfirmed")]
    rec("T-03", "M", "the counts add up to the total (accepted + failed + unconfirmed + skipped + pending)", sum(parts) == co["total"], f"{co}")
    rec("T-04", "M", "counts say 1 failed and 1 unconfirmed, not 2 failed", co.get("failed") == 1 and co.get("unconfirmed") == 1 and co.get("sent") == 2, co)
    rec("T-05", "M", "a job with some accepted and some not does not read as a plain failure: it has an outcome 'partly_accepted'", d1.get("outcome") == "partly_accepted", d1.get("outcome"))
    ok_sent = [a for a in d1["attempts"] if a["status"] == "sent"]
    rec("T-06", "S", "accepted messages carry WhatsApp's message id, others do not", all(a.get("message_id") for a in ok_sent) and all(not a.get("message_id") for a in d1["attempts"] if a["status"] != "sent"), len(ok_sent))
    gf, _ = mkgroup("AllFail", [("Eve", "+919811009999")])
    jf = wait_done(send(gf, "x"))
    gt, _ = mkgroup("TimeoutOnly", [("Tim", "+919811008888")])
    jt = wait_done(send(gt, "x"))
    ga, _ = mkgroup("AllOk", [("Ann", "+919811000001")])
    ja = wait_done(send(ga, "x"))
    rec("T-07", "S", "outcome tells all-refused, only-unknown and all-accepted jobs apart", (jf.get("outcome"), jt.get("outcome"), ja.get("outcome")) == ("none_accepted", "unconfirmed", "all_accepted"), (jf.get("outcome"), jt.get("outcome"), ja.get("outcome")))

    # ----- resend, website
    a_before = len(accepted_to())
    st, r2, _ = web("POST", f"/api/jobs/{j1}/resend", {})
    d2 = wait_done(get(r2, "id")) if st == 201 else {}
    people = sorted(a["contact_name"] for a in d2.get("attempts", []))
    rec("R-01", "M", "resend creates a new job with only the recipients that definitely failed", st == 201 and people == ["Chitra"], (st, people))
    rec("R-02", "M", "...so the unconfirmed one is not included by default and the accepted ones are not messaged again", "Dev" not in people and accepted_to().count(A) == 1 and accepted_to().count(B) == 1, people)
    rec("R-03", "M", "the new job links back to the original", get(r2, "resend_of") == j1 and get(d2, "resend_of") == j1, get(r2, "resend_of"))
    st, again, _ = web("POST", f"/api/jobs/{j1}/resend", {})
    rec("R-04", "S", "after that resend failed again the same recipient can be resent (a failed resend frees it)", st == 201, st)
    if st == 201:
        wait_done(get(again, "id"))
    # parallel: exactly one wins
    with cf.ThreadPoolExecutor(4) as ex:
        res = list(ex.map(lambda _: web("POST", f"/api/jobs/{j1}/resend", {}), range(4)))
    codes = sorted(r[0] for r in res)
    win = [r[1] for r in res if r[0] == 201 and isinstance(r[1], dict)]
    rec("R-05", "M", "four resends at the same moment make exactly one job (no duplicate resend)", codes == [201, 409, 409, 409], codes)
    if win:
        wait_done(win[0]["id"])
    st, inc, _ = web("POST", f"/api/jobs/{j1}/resend", {"include_unconfirmed": True})
    d4 = wait_done(get(inc, "id")) if st == 201 else {}
    rec("R-06", "M", "with the owner's explicit say-so the unconfirmed recipient is included too", st == 201 and sorted(a["contact_name"] for a in d4.get("attempts", [])) == ["Chitra", "Dev"], (st, [a["contact_name"] for a in d4.get("attempts", [])]))
    st, _b, _ = web("POST", f"/api/jobs/{ja['id']}/resend", {})
    rec("R-07", "S", "a job with nothing to resend is refused (409), no empty job is made", st == 409, (st, get(_b, "error")))
    # a running job
    gr, _ = mkgroup("Running", [("R1", "+919822000001"), ("R2", "+919822009999"), ("R3", "+919822000003")])
    jr = send(gr, "slow", delay=3)
    time.sleep(1)
    st, _b, _ = web("POST", f"/api/jobs/{jr}/resend", {})
    rec("R-08", "S", "a job that is still running cannot be resent yet (409)", st == 409, (st, get(_b, "error")))
    wait_done(jr)
    st, _b, _ = web("POST", "/api/jobs/99999/resend", {})
    rec("R-09", "S", "resend of an unknown job is 404", st == 404, st)
    st, _b, _ = call("POST", f"/api/jobs/{j1}/resend", {}, XHR, use_jar=False)
    rec("R-10", "S", "resend without a login is 401", st == 401, st)

    # ----- resend after the group and the contact are gone / changed (uses the snapshot)
    gd, (c_keep, c_gone) = mkgroup("Doomed", [("Fay", "+919833009999"), ("Gus", "+919833000002")])
    jd = send(gd, "doomed promo")
    wait_done(jd)
    web("PATCH", f"/api/groups/{gd}/contacts/{c_keep}", {"name": "Fay RENAMED", "phone": "+919844000000"})
    web("DELETE", f"/api/groups/{gd}/contacts/{c_gone}")
    web("DELETE", f"/api/groups/{gd}")
    open(healfile, "w").write("1")   # WhatsApp is fine from now on
    st, rd, _ = web("POST", f"/api/jobs/{jd}/resend", {})
    dd = wait_done(get(rd, "id")) if st == 201 else {}
    rec("R-11", "M", "resend works after the group is deleted and uses the number as it was when it failed, not the edited one", st == 201 and "+919833009999" in accepted_to() and "+919844000000" not in accepted_to(), (st, "+919833009999" in accepted_to()))
    rec("R-12", "S", "the resend job still shows the deleted group's name", get(dd, "group_name") == "Doomed" and get(dd, "group_deleted") is True, (get(dd, "group_name"), get(dd, "group_deleted")))
    st, _b, _ = web("POST", f"/api/jobs/{jd}/resend", {})
    rec("R-13", "M", "once a resend delivered, the same failure cannot be resent again (409)", st == 409, (st, get(_b, "error")))
    os.remove(healfile)

    # ----- opted-out recipient
    go, _ = mkgroup("OptOut", [("Hal", "+919855009999")])
    jo = send(go, "opt promo")
    wait_done(jo)
    web("POST", "/api/optout", {"phone": "+919855009999"})
    open(healfile, "w").write("1")
    st, ro, _ = web("POST", f"/api/jobs/{jo}/resend", {})
    do = wait_done(get(ro, "id")) if st == 201 else {}
    tried = [p for p, t, o in sentlog() if p.lstrip("+") == "919855009999"]
    rec("R-14", "M", "a failed recipient who has since opted out is not messaged by the resend", len(tried) == 1 and all(a["status"] == "skipped" for a in do.get("attempts", [])) and bool(do.get("attempts")), (st, len(tried), [a["status"] for a in do.get("attempts", [])]))
    os.remove(healfile)

    # ----- keys
    kb = web("POST", "/api/keys", {"name": "resender", "scopes": ["send:create", "jobs:read"], "expires_in_days": 1, "password": PW})[1]["secret"]
    kn = web("POST", "/api/keys", {"name": "reader", "scopes": ["jobs:read"], "expires_in_days": 1, "password": PW})[1]["secret"]
    K = {"X-API-Key": kb}; KN = {"X-API-Key": kn}
    gk, _ = mkgroup("ForKey", [("Ian", "+919866009999"), ("Jo", "+919866000002")])
    jk = send(gk, "key promo")
    wait_done(jk)
    before = len(sentlog())
    st1, _b, _ = call("POST", f"/api/jobs/{jk}/resend", {}, K, use_jar=False)
    rec("R-15", "M", "a key must send an Idempotency-Key to resend (400 without)", st1 == 400, (st1, get(_b, "error")))
    ik = {**K, "Idempotency-Key": "resend-eval-0001"}
    st2, k1, _ = call("POST", f"/api/jobs/{jk}/resend", {}, ik, use_jar=False)
    rec("R-16", "M", "a key's resend is held for approval and nothing is sent yet", st2 == 201 and get(k1, "status") == "awaiting_approval" and len(sentlog()) == before, (st2, get(k1, "status")))
    st3, k2, h3 = call("POST", f"/api/jobs/{jk}/resend", {}, ik, use_jar=False)
    st4, _b, _ = call("POST", f"/api/jobs/{jk}/resend", {"include_unconfirmed": True}, ik, use_jar=False)
    rec("R-17", "S", "the same Idempotency-Key replays the same job (200) and a different request under it is 409", st3 == 200 and get(k2, "id") == get(k1, "id") and st4 == 409, (st3, st4))
    st5, _b, _ = call("POST", f"/api/jobs/{jk}/resend", {}, {**KN, "Idempotency-Key": "resend-eval-0002"}, use_jar=False)
    rec("R-18", "S", "a key without send:create cannot resend (403)", st5 == 403, st5)
    open(healfile, "w").write("1")
    if get(k1, "id"):
        web("POST", f"/api/jobs/{get(k1, 'id')}/approve")
    dk = wait_done(get(k1, "id"))
    rec("R-19", "M", "after approval the key's resend sends only to the failed recipient", [a["contact_name"] for a in dk.get("attempts", [])] == ["Ian"] and "+919866009999" in accepted_to() and "+919866000002" in accepted_to() and accepted_to().count("+919866000002") == 1, [a["contact_name"] for a in dk.get("attempts", [])])
    os.remove(healfile)
    gc, _ = mkgroup("Capped", [(f"P{i}", f"+91987700{i:02d}9999") for i in range(1, 5)])
    jc = send(gc, "cap promo")
    wait_done(jc)
    st6, _b, _ = call("POST", f"/api/jobs/{jc}/resend", {}, {**K, "Idempotency-Key": "resend-eval-0003"}, use_jar=False)
    rec("R-20", "S", "a key's resend counts against the daily cap (429 when it would exceed it)", st6 == 429, (st6, get(_b, "error")))

    # ----- how the app talks about it (static)
    api_md = open(os.path.join(ROOT, "docs", "API.md"), encoding="utf-8").read()
    rec("T-08", "S", "API.md explains that sent means accepted by WhatsApp (not delivered) and documents 'unconfirmed' and resend", "unconfirmed" in api_md and "/resend" in api_md and re.search(r"not (yet )?(confirm|deliver)", api_md, re.I) is not None, "")
    dash = open(os.path.join(ROOT, "frontend", "src", "app", "dashboard", "page.tsx"), encoding="utf-8").read()
    rec("T-09", "C", "the dashboard does not call accepted-by-WhatsApp messages plain 'Sent'", 'label: "Sent (24h)"' not in dash, "")
    badge = open(os.path.join(ROOT, "frontend", "src", "components", "StatusBadge.tsx"), encoding="utf-8").read()
    row = open(os.path.join(ROOT, "frontend", "src", "components", "history", "JobRow.tsx"), encoding="utf-8").read()
    jo_ts = open(os.path.join(ROOT, "frontend", "src", "lib", "jobOutcome.ts"), encoding="utf-8").read() if os.path.exists(os.path.join(ROOT, "frontend", "src", "lib", "jobOutcome.ts")) else ""
    rec("T-10", "S", "the UI has a state and hint for 'unconfirmed' and shows the job outcome", "unconfirmed" in badge and "jobBadge" in row and "partly_accepted" in jo_ts, "")
    rec("R-21", "S", "History offers 'resend failed' with a confirmation and labels resend jobs", "resend" in row.lower() and "resend_of" in row, "")

    # ----- cap counts messages that may have gone out
    c = con()
    may_have = c.execute("select count(*) from send_attempt where status in ('sent','unconfirmed') or error like 'send_timeout%'").fetchone()[0]
    c.close()
    sys.path.insert(0, os.path.join(sys.argv[0] and os.path.dirname(os.path.abspath(__file__))))
    # seed the restart scenario: a running job cut off mid-send, plus legacy timeout rows
    c = con()
    gid = c.execute("select id from friend_group where name='Mixed'").fetchone()[0]
    cid = c.execute("select id from contact where group_id=?", (gid,)).fetchone()[0]
    now = time.strftime("%Y-%m-%d %H:%M:%S.000000", time.gmtime())
    cur = c.execute("insert into send_job (group_id,group_name,message,status,started_at,min_delay_s,max_delay_s,created_at) values (?,?,?,?,?,1,1,?)", (gid, "Mixed", "cut off", "running", now, now))
    rj = cur.lastrowid
    for i in range(3):
        c.execute("insert into send_attempt (job_id,contact_id,status,phone_e164,contact_name) values (?,?,?,?,?)", (rj, cid, "pending", f"+91990000000{i}", f"Cut{i}"))
    cur = c.execute("insert into send_job (group_id,group_name,message,status,started_at,finished_at,min_delay_s,max_delay_s,created_at) values (?,?,?,?,?,?,1,1,?)", (gid, "Mixed", "legacy", "failed", now, now, now))
    lj = cur.lastrowid
    c.execute("insert into send_attempt (job_id,contact_id,status,phone_e164,contact_name,error) values (?,?,?,?,?,?)", (lj, cid, "failed", "+919900001111", "OldTimeout", "send_timeout: no answer from WhatsApp in 30s (it may still be delivered)"))
    c.execute("insert into send_attempt (job_id,contact_id,status,phone_e164,contact_name,error) values (?,?,?,?,?,?)", (lj, cid, "failed", "+919900002222", "OldRefused", "rejected by WhatsApp: not a registered user"))
    c.commit(); c.close()
    json.dump({"rj": rj, "lj": lj, "may_have": may_have}, open(statef, "w"))
    # cap check needs the app's own accounting
    st, usage, _ = web("GET", "/api/jobs?limit=1")
else:
    st0 = json.load(open(statef))
    login()
    d = web("GET", f"/api/jobs/{st0['rj']}")[1]
    at = sorted(d["attempts"], key=lambda a: a["id"])
    rec("T-11", "M", "after a crash, the recipient that may have been in flight is 'unconfirmed', not 'failed'", d["status"] == "failed" and at[0]["status"] == "unconfirmed", [a["status"] for a in at])
    rec("T-12", "M", "...and the ones never attempted are 'failed' with 'nothing was sent' (safe to resend)", all(a["status"] == "failed" and "nothing was sent" in (a["error"] or "") for a in at[1:]), [(a["status"], (a["error"] or "")[:40]) for a in at[1:]])
    rec("T-13", "S", "the crashed job reads honestly: nothing counted as accepted, one unconfirmed, two failed", d["counts"].get("unconfirmed") == 1 and d["counts"]["failed"] == 2 and d["counts"]["sent"] == 0, d["counts"])
    dl = web("GET", f"/api/jobs/{st0['lj']}")[1]
    ls = {a["contact_name"]: a["status"] for a in dl["attempts"]}
    rec("T-14", "S", "after upgrading, old send_timeout rows become 'unconfirmed' and refused ones stay 'failed'", ls.get("OldTimeout") == "unconfirmed" and ls.get("OldRefused") == "failed", ls)
    sys.path.insert(0, os.environ.get("WATIFY_BACK") or os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "backend")))
    c = sqlite3.connect(appdb)
    expected = c.execute("select count(*) from send_attempt join send_job on send_job.id=send_attempt.job_id where (send_attempt.status in ('sent','unconfirmed') and coalesce(send_attempt.sent_at, send_job.started_at) >= datetime('now','-1 day')) or (send_attempt.error like 'send_timeout%')").fetchone()[0]
    c.close()
    os.environ["WATIFY_APP_DB"] = appdb
    from app import caps  # noqa: E402
    from sqlmodel import Session  # noqa: E402
    from app.db import engine  # noqa: E402
    with Session(engine) as s:
        used = caps.used(s)
    rec("T-15", "M", "the 24-hour cap counts messages that may have gone out (unconfirmed), not only accepted ones", used >= expected, f"used={used} may-have-gone-out={expected}")

W_ = {"M": 3, "S": 2, "C": 1}
V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
prev = json.load(open(out)) if os.path.exists(out) else []
allr = prev + results
json.dump(allr, open(out, "w"), indent=1)
got = sum(W_[r["tier"]] * V[r["result"]] for r in allr); tot = sum(W_[r["tier"]] for r in allr)
mf = [r["id"] for r in allr if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n[{pass_}] {sum(r['result']=='PASS' for r in allr)}/{len(allr)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
