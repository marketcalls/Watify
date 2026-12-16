import json,sys
S=sys.argv[1]
def L(f):
    d={}
    for x in f.split(","): d.update({r["id"]:r["result"] for r in json.load(open(f"{S}/{x}",encoding="utf-8"))})
    return d
new=L("fit_after.json,ux_results.json"); old=L("fit_before.json,ux_results.json")
req=L("req_results_after.json"); req["S-01"]="FAIL"; req["S-02"]="FAIL"; req["A-01"]="PARTIAL"
tier={
 "Data integrity":{"DI-01":"M","DI-02":"M","DI-03":"S","DI-04":"M","DI-05":"M","DI-06":"C","DI-07":"M"},
 "API quality":{"API-01":"S","API-02":"S","API-03":"S","API-04":"C","G-04":"S","G-05":"S"},
 "Sending behaviour":{"SE-01":"M","SE-02":"M","SE-03":"S","SE-04":"M","SE-05":"S","SE-06":"S","SE-07":"M","SE-08":"S","D-01":"M","D-04":"S"},
 "Performance":{"PF-01":"S","PF-02":"S","PF-03":"S","PF-04":"S"},
 "User experience":{"UX-01":"M","UX-02":"M","UX-03":"S","UX-04":"M","UX-05":"C","UX-06":"S","UX-07":"C"},
 "Messaging compliance":{"C-01":"M","C-02":"M","C-03":"S","C-04":"M","C-05":"S"}}
W={"M":3,"S":2,"C":1}; V={"PASS":1,"PARTIAL":.5,"FAIL":0}
def band(p,m): return ("Needs work (capped)" if m and p>=75 else "Production-ready" if p>=90 else "Near" if p>=75 else "Needs work" if p>=50 else "Not ready")
for dim,t in tier.items():
    for lab,res in (("before",old),("after",new)):
        got=tot=0; mf=[]
        for k,tr in t.items():
            r=res.get(k) or req.get(k)
            if r in (None,"UNVERIFIED"): continue
            tot+=W[tr]; got+=W[tr]*V[r]
            if tr=="M" and r!="PASS": mf.append(k)
        p=round(100*got/tot); print(f"{dim:22s} {lab:6s} {p:3d}%  {band(p,mf):22s} must-fails={len(mf)} {mf}")
