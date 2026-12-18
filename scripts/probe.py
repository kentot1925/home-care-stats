import urllib.request, io, json, openpyxl
H={"User-Agent":"Mozilla/5.0 (ClearDesk data probe)"}
def get(u): return urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=120).read()
SOCS=["31-1120","43-6013","43-4051","43-5032","43-4161","43-3021","43-3031","43-6014","43-9061","43-4171","43-1011","29-2072","13-1071","43-4111","43-9041","43-0000","00-0000"]
try:
    wb=openpyxl.load_workbook(io.BytesIO(get("https://www.bls.gov/emp/ind-occ-matrix/occupation.xlsx")),read_only=True,data_only=True)
    print("OCC SHEETS",wb.sheetnames)
    for ws in wb.worksheets:
        if "1.2" in ws.title:
            for i,row in enumerate(ws.iter_rows(values_only=True)):
                if i<3: print("HDR",ws.title,row)
                if row and any(str(c).strip() in SOCS for c in row[:3] if c): print("OCC",ws.title,row)
except Exception as e: print("OCC ERR",e)
try:
    wb=openpyxl.load_workbook(io.BytesIO(get("https://www.bls.gov/emp/ind-occ-matrix/matrix.xlsx")),read_only=True,data_only=True)
    print("MAT SHEETS",wb.sheetnames)
    for ws in wb.worksheets:
        for i,row in enumerate(ws.iter_rows(values_only=True)):
            if i<2: print("MHDR",ws.title,row)
            r=[str(c) if c is not None else "" for c in row]
            if any(x in ("621600","624120") for x in r) and any(s in r for s in SOCS): print("MAT",row)
except Exception as e: print("MAT ERR",e)
ids=["OEUN000000062160000000001","OEUN000000062160043000001","OEUN000000062160031112001","OEUN000000062160031112008","OEUN000000062412031112008","OEUN000000062412043000001","OEUN000000062412000000001","OEUN000000000000043601308",
     "CES6562160003","CES6562412003","CEU6562160003","JTS620000000000000JOR","JTS620000000000000QUR","JTS620000000000000JOL","JTU620000000000000QUR"]
req=urllib.request.Request("https://api.bls.gov/publicAPI/v1/timeseries/data/",data=json.dumps({"seriesid":ids,"startyear":"2025","endyear":"2026"}).encode(),headers={"Content-Type":"application/json"})
d=json.loads(urllib.request.urlopen(req,timeout=60).read()); print("API",d.get("status"),d.get("message"))
for s in d.get("Results",{}).get("series",[]): print("SER",s["seriesID"],len(s["data"]),s["data"][:2])
