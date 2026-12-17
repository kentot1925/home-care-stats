import json, urllib.request
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent":"ClearDesk-probe"}), timeout=60) as r:
            t = r.read().decode()
        print("OK", u, "\n", t[:1500], "\n")
    except Exception as e:
        print("ERR", u, e, "\n")
def post(ids):
    req = urllib.request.Request("https://api.bls.gov/publicAPI/v1/timeseries/data/", data=json.dumps({"seriesid":ids,"startyear":"2025","endyear":"2026"}).encode(), headers={"Content-Type":"application/json"})
    d = json.loads(urllib.request.urlopen(req, timeout=60).read())
    print(d.get("status"), d.get("message"))
    for s in d.get("Results",{}).get("series",[]):
        print(s["seriesID"], len(s["data"]), s["data"][:2])
B="https://api.census.gov/data/2022/ecnbasic"
get(B+"/variables.json")
for n in ("238220","531","5311","5312","5313"):
    get(B+f"?get=NAICS2022_LABEL,FIRM,ESTAB,RCPTOT,PAYANN,EMP&for=us:*&NAICS2022={n}")
get("https://api.census.gov/data/2022/ecncomp?get=NAICS2017_LABEL,ESTAB,RCPTOT,RCPTOT_P,ESTAB_P,EMP,EMP_P&for=us:*&NAICS2017=238220")
get("https://api.census.gov/data/2022/ecncomp/variables.json")
for ds in ("resconst","ressales","hv"):
    get(f"https://api.census.gov/data/timeseries/eits/{ds}/variables.json")
    get(f"https://api.census.gov/data/timeseries/eits/{ds}?get=cell_value,data_type_code,category_code,seasonally_adj,time_slot_id,error_data&time=2025")
post(["PCU23822X23822X","PCU531210531210","PCU531120531120","PCU531311531311","PCU5312105312101","PCU531110531110"])
