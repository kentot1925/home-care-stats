import urllib.request, zipfile, io, openpyxl
H={"User-Agent":"Mozilla/5.0 ClearDesk-probe"}
z=zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(urllib.request.Request("https://www.cms.gov/files/zip/nhe-tables.zip",headers=H),timeout=90).read()))
print("NAMES",z.namelist())
wb=openpyxl.load_workbook(io.BytesIO(z.read("Table 14 Home Health Care Expenditures.xlsx")),data_only=True)
for ws in wb.worksheets:
    print("SHEET",ws.title)
    for row in ws.iter_rows(values_only=True):
        vals=[v for v in row if v is not None]
        if vals: print("ROW",vals[:16])
