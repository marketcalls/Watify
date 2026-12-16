import json, http.client
def call(m, p, b=None, ck=None):
    h={"X-Requested-With":"XMLHttpRequest"}
    if ck: h["Cookie"]="; ".join(f"{k}={v}" for k,v in ck.items())
    d=None
    if b is not None: d=json.dumps(b).encode(); h["Content-Type"]="application/json"
    c=http.client.HTTPConnection("127.0.0.1",18765,timeout=30); c.request(m,p,body=d,headers=h); r=c.getresponse(); t=r.read().decode()
    sc=[v for k,v in r.getheaders() if k.lower()=="set-cookie"]; c.close(); return r.status,t,sc
s,t,sc=call("POST","/api/auth/login",{"username":"owner","password":"twelve-chars"})
ck={x.split("=",1)[0]:x.split("=",1)[1].split(";",1)[0] for x in sc}
print("W-01 GET /api/wa/state            ->", *call("GET","/api/wa/state",ck=ck)[:2])
print("W-02 POST /api/wa/test/to bad     ->", *call("POST","/api/wa/test/to",{"phone":"abc","text":"x"},ck)[:2])
print("W-03 POST /api/wa/test/to 10-digit->", *call("POST","/api/wa/test/to",{"phone":"9876543210","text":"x"},ck)[:2])
print("W-04 POST /api/wa/test/self (disc)->", *call("POST","/api/wa/test/self",{"text":"x"},ck)[:2])
print("W-05 no auth GET /api/wa/state    ->", *call("GET","/api/wa/state")[:2])
