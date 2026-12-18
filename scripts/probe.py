import json, sys
sys.path.insert(0, "scripts")
import probe_fetch as fd
w = fd.fetch_workforce_occ(None)
t = fd.fetch_labor_trends(None)
print("WFJSON" + json.dumps(w))
print("LTJSON" + json.dumps(t))
