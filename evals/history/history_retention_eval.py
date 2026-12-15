"""Send-history retention eval: does deleting or editing groups and contacts
leave the record of what was sent intact?

usage: history_retention_eval.py PHASE PORT APP_DB OUT_JSON
  PHASE seed  : build a legacy-style database through the API plus direct SQL
                (run against the OLD code, so the data looks like real history)
  PHASE check : run the checks against whichever code is serving PORT
Weights M=3 S=2 C=1; PASS=1 PARTIAL=.5 FAIL=0. Nothing is sent to WhatsApp.
"""
import json, sqlite3, sys, urllib.error, urllib.request, http.cookiejar
from datetime import datetime, timedelta, timezone

phase, port, appdb, out = sys.argv[1:5]
base = f"http://127.0.0.1:{port}"
PW = "Throwaway-" + "x9Qm2" + "-pass-77"
jar = http.cookiejar.CookieJar()
sess = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
bare = urllib.request.build_opener()


def call(op, method, path, body=None, h=None):
    r = urllib.request.Request(base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                               headers={"Content-Type": "application/json", **(h or {})})
    try:
        with op.open(r, timeout=30) as x:
            raw = x.read()
            return x.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw


W = {"X-Requested-With": "XMLHttpRequest"}
web = lambda m, p, b=None: call(sess, m, p, b, W)  # noqa: E731
now = datetime.now(timezone.utc)
ts = lambda d: (now + d).strftime("%Y-%m-%d %H:%M:%S.%f")  # noqa: E731

if phase == "seed":
    web("POST", "/api/auth/register", {"username": "histowner", "password": PW})
    web("POST", "/api/auth/login", {"username": "histowner", "password": PW})
    ids = {}
    for name, people in {
        "Alpha": [("Asha", "+919800000001"), ("Ravi", "+919800000002")],
        "Beta": [("Bala", "+919800000003")],
        "Gamma": [("Gita", "+919800000004")],
        "Delta": [("Dev", "+919800000005")],   # created last: its id gets reused after it is deleted
    }.items():
        gid = web("POST", "/api/groups", {"name": name})[1]["id"]
        cids = [web("POST", f"/api/groups/{gid}/contacts", {"name": n, "phone": p})[1]["id"] for n, p in people]
        ids[name] = {"gid": gid, "cids": cids}
    con = sqlite3.connect(appdb)

    def job(group, msg, status, when=None, started=None, finished=None):
        cur = con.execute(
            "insert into send_job (group_id,message,status,scheduled_at,started_at,finished_at,min_delay_s,max_delay_s,created_at) values (?,?,?,?,?,?,3,30,?)",
            (ids[group]["gid"], msg, status, when, started, finished, ts(timedelta(hours=-5))))
        return cur.lastrowid

    def attempt(jid, cid, status, err=None):
        # legacy rows: no phone/name snapshot (as written before the audience was copied)
        con.execute("insert into send_attempt (job_id,contact_id,status,sent_at,error) values (?,?,?,?,?)",
                    (jid, cid, status, ts(timedelta(hours=-4)) if status == "sent" else None, err))

    out_ids = {}
    j = job("Alpha", "Alpha promo", "completed", None, ts(timedelta(hours=-4)), ts(timedelta(hours=-4)))
    for cid in ids["Alpha"]["cids"]:
        attempt(j, cid, "sent")
    out_ids["alpha_job"] = j
    j = job("Beta", "Beta done", "failed", None, ts(timedelta(hours=-3)), ts(timedelta(hours=-3)))
    attempt(j, ids["Beta"]["cids"][0], "failed", "wa_not_ready:disconnected")
    out_ids["beta_job"] = j
    j = job("Beta", "Beta later", "scheduled", ts(timedelta(days=1)))
    out_ids["beta_sched"] = j
    j = job("Gamma", "Gamma running", "running", None, ts(timedelta(minutes=-1)))
    attempt(j, ids["Gamma"]["cids"][0], "pending")
    out_ids["gamma_run"] = j
    j = job("Delta", "Delta promo", "completed", None, ts(timedelta(hours=-2)), ts(timedelta(hours=-2)))
    attempt(j, ids["Delta"]["cids"][0], "sent")
    out_ids["delta_job"] = j
    con.commit(); con.close()
    json.dump({"ids": ids, "jobs": out_ids}, open(out, "w"))
    print("seeded", out_ids)
    sys.exit(0)

# ------------------------------------------------------------------ checks
seed = json.load(open(out + ".seed"))
ids, J = seed["ids"], seed["jobs"]
results = []


def rec(cid, tier, desc, ok, actual=""):
    r = "PASS" if ok is True else ("PARTIAL" if ok == "partial" else "FAIL")
    results.append(dict(id=cid, tier=tier, desc=desc, result=r, actual=str(actual)[:200]))
    print(f"{cid:6s} {tier} {r:7s} {desc}  | {str(actual)[:110]}", flush=True)


st, _ = web("POST", "/api/auth/login", {"username": "histowner", "password": PW})
assert st == 200, st
con = sqlite3.connect(appdb)
count = lambda sql, *a: con.execute(sql, a).fetchone()[0]  # noqa: E731


def jobs_by_id():
    st, lst = web("GET", "/api/jobs?limit=500")
    return st, {j["id"]: j for j in (lst if isinstance(lst, list) else [])}


def detail(jid):
    return web("GET", f"/api/jobs/{jid}")


# keys for the key-side checks
k = web("POST", "/api/keys", {"name": "tester", "scopes": ["groups:read", "groups:delete", "contacts:write", "jobs:read", "send:create", "groups:write"], "expires_in_days": 7, "password": PW})[1]["secret"]
K = {"X-API-Key": k}
key = lambda m, p, b=None: call(bare, m, p, b, K)  # noqa: E731

sent_before = count("select count(*) from send_attempt where status='sent'")
a_attempts_before = count("select count(*) from send_attempt where job_id=?", J["alpha_job"])

# --- contact edits and deletes must not rewrite the past (legacy rows had no snapshot)
a_gid, (a1, a2) = ids["Alpha"]["gid"], ids["Alpha"]["cids"]
web("PATCH", f"/api/groups/{a_gid}/contacts/{a1}", {"name": "Asha RENAMED", "phone": "+919811111111"})
st, d = detail(J["alpha_job"])
names = {a["contact_name"] for a in d["attempts"]} if st == 200 else set()
phones = " ".join(a["contact_phone_redacted"] for a in d["attempts"]) if st == 200 else ""
rec("R-01", "M", "renaming and changing a contact's number does not rewrite a past job's recipients", st == 200 and "Asha" in names and "Asha RENAMED" not in names and "9811" not in phones, f"{st} {sorted(names)} {phones}")
web("DELETE", f"/api/groups/{a_gid}/contacts/{a2}")
st, d = detail(J["alpha_job"])
names = {a["contact_name"] for a in d["attempts"]} if st == 200 else set()
rec("R-02", "M", "deleting a contact does not blank or drop them from a past job", st == 200 and "Ravi" in names and len(d["attempts"]) == a_attempts_before, f"{st} {sorted(names)}")
web("POST", f"/api/groups/{a_gid}/contacts", {"name": "Newcomer", "phone": "+919822222222"})   # may reuse the deleted contact's id
st, d = detail(J["alpha_job"])
names = {a["contact_name"] for a in d["attempts"]} if st == 200 else set()
rec("R-03", "M", "a new contact that reuses a deleted contact's id does not take over the old record", st == 200 and "Newcomer" not in names, f"{sorted(names)}")

# --- blocking deletes while a job is waiting or running (website)
b_gid, g_gid = ids["Beta"]["gid"], ids["Gamma"]["gid"]
st, b = web("DELETE", f"/api/groups/{b_gid}")
rec("R-04", "M", "the website cannot delete a group that has a scheduled job (409 group_has_active_jobs)", st == 409 and isinstance(b, dict) and b.get("error") == "group_has_active_jobs", f"{st} {b if st != 204 else ''}")
st, jb = jobs_by_id()
rec("R-05", "M", "...and the scheduled job is still there afterwards", J["beta_sched"] in jb and jb[J["beta_sched"]]["status"] == "scheduled", f"{st}")
st, b = web("DELETE", f"/api/groups/{g_gid}")
rec("R-06", "M", "the website cannot delete a group while a job is running", st == 409, st)
st, b = key("DELETE", f"/api/groups/{g_gid}")
rec("R-07", "S", "a key cannot either (409 group_has_active_jobs, unchanged)", st == 409 and isinstance(b, dict) and b.get("error") == "group_has_active_jobs", st)

# --- deleting a group with only finished jobs keeps the history
web("DELETE", f"/api/jobs/{J['beta_sched']}")                  # cancel the waiting job so Beta can go
st, b = web("DELETE", f"/api/groups/{b_gid}")
rec("R-08", "M", "a group with only finished/cancelled jobs can be deleted", st == 204, st)
st, jb = jobs_by_id()
rec("R-09", "M", "deleting the group does not delete its jobs: they still appear in the job list", J["beta_job"] in jb and J["beta_sched"] in jb, f"{st} have={sorted(set(jb) & {J['beta_job'], J['beta_sched']})}")
st, d = detail(J["beta_job"])
rec("R-10", "M", "a deleted group's job still opens, with its message and its recipient results", st == 200 and d.get("message") == "Beta done" and len(d.get("attempts", [])) == 1 and d["attempts"][0]["status"] == "failed", f"{st}")
rec("R-11", "M", "the job still says which group it was (name kept)", st == 200 and d.get("group_name") == "Beta", d.get("group_name") if st == 200 else st)
rec("R-12", "S", "the job says its group was deleted (group_deleted)", st == 200 and d.get("group_deleted") is True, d.get("group_deleted") if st == 200 else st)
rec("R-13", "M", "the recipient's name and number survive the group delete", st == 200 and d["attempts"][0]["contact_name"] == "Bala" and "0003" in d["attempts"][0]["contact_phone_redacted"], d["attempts"][0] if st == 200 and d.get("attempts") else st)
rec("R-14", "S", "a key with jobs:read can still read it", key("GET", f"/api/jobs/{J['beta_job']}")[0] == 200, key("GET", f"/api/jobs/{J['beta_job']}")[0])

# --- id reuse: delete the newest group, make another; old jobs must not move to it
d_gid = ids["Delta"]["gid"]
web("DELETE", f"/api/groups/{d_gid}")
new = web("POST", "/api/groups", {"name": "Epsilon"})[1]
st, d = detail(J["delta_job"])
rec("R-15", "M", "a new group that gets the deleted group's id does not adopt its old jobs", st == 200 and d.get("group_name") == "Delta", f"new group id={new['id']} old id={d_gid}; job says '{d.get('group_name')}'")
st, lst = web("GET", f"/api/jobs?group_id={new['id']}")
rec("R-16", "M", "the new group's own job list is empty", st == 200 and lst == [], f"{st} {len(lst) if isinstance(lst, list) else lst}")
st, _ = web("DELETE", f"/api/groups/{new['id']}")
rec("R-17", "S", "the new group deletes freely (old jobs do not hold it)", st == 204, st)

# --- counters and sends
rec("R-18", "S", "messages already sent still count toward the 24-hour cap after their group is deleted", count("select count(*) from send_attempt where status='sent'") == sent_before, f"{count('select count(*) from send_attempt where status=?', 'sent')} vs {sent_before}")
st, b = key("POST", "/api/send", {"group_id": b_gid, "message": "x", "schedule": "now"})
rec("R-19", "S", "sending to a deleted group is 404", st in (404, 400) and (st == 404 or b.get("error") == "idempotency_key_required"), st)
st, lst = web("GET", "/api/jobs?limit=500")
rec("R-20", "S", "the job list returns every job, deleted groups included (nothing missing)", isinstance(lst, list) and len(lst) == 5, len(lst) if isinstance(lst, list) else lst)

# --- migration of the legacy database
cols = {r[1] for r in con.execute("pragma table_info(send_attempt)")}
snap = count("select count(*) from send_attempt where phone_e164 is null or contact_name is null") if "phone_e164" in cols else -1
rec("R-21", "S", "after upgrading, every old recipient row carries its own name and number (backfilled)", snap == 0, f"rows without a snapshot: {snap}")
jcols = {r[1] for r in con.execute("pragma table_info(send_job)")}
nogroup = count("select count(*) from send_job where group_name is null or group_name=''") if "group_name" in jcols else -1
rec("R-22", "S", "after upgrading, every old job carries its group's name", nogroup == 0, f"jobs without a group name: {nogroup}")
ok = web("GET", "/api/health")[0] == 200 and web("GET", "/api/groups")[0] == 200
rec("R-23", "M", "the upgraded backend starts and serves the old database", ok, "")

W_ = {"M": 3, "S": 2, "C": 1}
V = {"PASS": 1, "PARTIAL": .5, "FAIL": 0}
got = sum(W_[r["tier"]] * V[r["result"]] for r in results); tot = sum(W_[r["tier"]] for r in results)
mf = [r["id"] for r in results if r["tier"] == "M" and r["result"] != "PASS"]
print(f"\n{sum(r['result']=='PASS' for r in results)}/{len(results)} pass, weighted {round(100*got/tot)}%, must-fails {mf}")
json.dump(results, open(out, "w"), indent=1)
