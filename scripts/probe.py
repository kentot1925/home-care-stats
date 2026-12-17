import urllib.request
for code in ("238220","531","5311","5312","5313"):
    for y in ("2025","2024"):
        u=f"https://data.bls.gov/cew/data/api/{y}/a/industry/{code}.csv"
        try:
            t=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"ClearDesk-probe"}),timeout=60).read().decode()
            lines=t.splitlines(); print("OK",u,len(lines)); print(lines[0][:600])
            for l in lines[1:]:
                if l.startswith('"US000"') or l.startswith('"06000"'): print(l[:600])
        except Exception as e: print("ERR",u,e)
