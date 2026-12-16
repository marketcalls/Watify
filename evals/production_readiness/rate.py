import json,sys
S=sys.argv[1]
L=lambda f:{r["id"]:r["result"] for r in json.load(open(f"{S}/{f}",encoding="utf-8"))}
new=L("prod_baseline_p1.json"); new.update(L("prod_baseline_p2.json"))          # after the auth fix
old=L("prod_before_p1.json");  old.update(L("prod_before_p2.json"))              # pre-fix code
old["PRD-11"]="FAIL"                                                             # AU-13 failed on the old code
au_new=L("auth_after1.json"); au_old=L("auth_baseline.json")
tier=dict(
 SEC={"SEC-01":"S","SEC-02":"M","SEC-03a":"S","SEC-04":"M","SEC-05":"S","SEC-06":"M","SEC-07":"S","SEC-08":"S","SEC-09":"S","SEC-10":"M","SEC-11":"S","SEC-12":"S","SEC-13":"C","SEC-14":"M","SEC-15":"M","SEC-16":"S","SEC-17":"M","SEC-18":"S"},
 AU={**{k:"M" for k in ["AU-01","AU-02","AU-03","AU-04","AU-05","AU-05a","AU-06","AU-11","AU-12","AU-13","AU-14","AU-15","AU-16","AU-17","AU-17a","AU-19"]},**{k:"S" for k in ["AU-07","AU-08","AU-09","AU-10","AU-18","AU-21"]},"AU-20":"C"},
 PRD={"PRD-01":"S","PRD-02":"M","PRD-03":"S","PRD-04":"M","PRD-05":"M","PRD-06":"S","PRD-07":"S","PRD-08":"S","PRD-09":"S","PRD-10":"S","PRD-11":"M","PRD-12":"C"},
 ROB={"ROB-01":"S","ROB-02":"M","ROB-03":"S","ROB-04":"S","ROB-05":"S","ROB-06":"M","ROB-07":"M"},
 CAR={"F-02":"M","F-05":"M","F-06":"M","J-16":"S","G-07":"S","J-18":"C","P-03":"S","D-03":"S","J-14":"S","J-17":"M"})
carried={"F-02":"FAIL","F-05":"FAIL","F-06":"FAIL","J-16":"FAIL","G-07":"FAIL","J-18":"FAIL","P-03":"FAIL","D-03":"FAIL","J-14":"PASS","J-17":"PASS"}
W={"M":3,"S":2,"C":1}
def score(groups,res):
    got=tot=0;mf=[]
    for g in groups:
        for k,t in tier[g].items():
            r=res.get(k) or carried.get(k)
            if r in (None,"UNVERIFIED"): continue
            tot+=W[t]; got+=W[t]*(r=="PASS")
            if t=="M" and r!="PASS": mf.append(k)
    return round(100*got/tot),len(mf),mf,tot
def band(p,m): 
    b="Production-ready" if p>=90 else "Near" if p>=75 else "Needs work" if p>=50 else "Not ready"
    return ("Needs work (capped)" if m and p>=75 else b)
for name,(g,ro,rn) in {"Security (auth + hardening)":(["SEC","AU"],(old,au_old),(new,au_new)),"  of which auth":(["AU"],(old,au_old),(new,au_new)),
        "  of which hardening":(["SEC"],(old,au_old),(new,au_new)),"Production-grade":(["PRD"],(old,au_old),(new,au_new)),
        "Robustness":(["ROB","CAR"],(old,au_old),(new,au_new))}.items():
    for lab,(r,a) in (("before",ro),("after",rn)):
        res={**r,**a}
        p,m,mf,t=score(g,res); print(f"{name:30s} {lab:6s} {p:3d}%  must-fails={m} {band(p,m)}  {mf}")
