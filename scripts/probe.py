import urllib.request
for code in ("23822","2382"):
    u=f"https://data.bls.gov/cew/data/api/2025/a/industry/{code}.csv"
    try:
        t=urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"ClearDesk-probe"}),timeout=60).read().decode()
        lines=t.splitlines(); print("OK",u,len(lines))
        for l in lines[1:]:
            if l.startswith('"US000"') or l.startswith('"06000"'): print(l[:400])
    except Exception as e: print("ERR",u,e)
