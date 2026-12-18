import urllib.request, zipfile, io, csv
H={"User-Agent":"Mozilla/5.0 ClearDesk-probe"}
def get(u):
    return urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=90).read()
for code in ("6216","62412"):
    for y in ("2025",):
        try:
            t=get(f"https://data.bls.gov/cew/data/api/{y}/a/industry/{code}.csv").decode()
            for r in csv.DictReader(io.StringIO(t)):
                if r["area_fips"]=="US000" and r["own_code"] in ("5","0","8","3","2","1") :
                    print("QCEW",code,y,r["own_code"],r["agglvl_code"],r["annual_avg_estabs"],r["annual_avg_emplvl"],r["total_annual_wages"],r["avg_annual_pay"],r.get("oty_annual_avg_estabs_pct_chg"),r.get("oty_annual_avg_emplvl_pct_chg"))
        except Exception as e: print("QCEW ERR",code,y,e)
for u in ("https://www.cms.gov/files/zip/nhe-tables.zip","https://www.cms.gov/files/zip/national-health-expenditures-type-service-and-source-funds-cy-1960-2024.zip","https://www.cms.gov/files/zip/national-health-expenditures-type-service-and-source-funds-cy-1960-2025.zip"):
    try:
        z=zipfile.ZipFile(io.BytesIO(get(u))); print("ZIP OK",u,z.namelist()[:40])
        for n in z.namelist():
            if ("14" in n.split("/")[-1][:12] and "able" in n) or n.lower().endswith(".csv"):
                print("FILE",n)
        for n in z.namelist():
            if n.lower().endswith(".csv"):
                rows=list(csv.reader(io.StringIO(z.read(n).decode("latin-1"))))
                for i,r in enumerate(rows):
                    if r and "Home Health" in r[0]:
                        print("ROWBLOCK",n,i); 
                        for rr in rows[i:i+12]: print("  ",[c for c in rr][:1]+rr[-8:])
                        break
    except Exception as e: print("ZIP ERR",u,e)
