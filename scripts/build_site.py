#!/usr/bin/env python3
"""Build the static site in ./site from the data files.

Reads:  data/live_data.json   (written by fetch_data.py)
        data/status.json      (optional, written by fetch_data.py)
        config/yearly_data.json (edited by hand once a year)
Writes: site/index.html, site/hvac/index.html, site/real-estate/index.html, site/data/*.csv, site/data/*.json

The page is one self-contained HTML file with no external scripts or fonts,
so it opens the same way from GitHub Pages, a web server or a laptop.
"""

from __future__ import annotations

import csv
import json
import shutil

import build_industry
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def load(path: Path, default=None):
    return json.loads(path.read_text()) if path.exists() else default


def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def build(out: Path = SITE) -> Path:
    live = load(ROOT / "data" / "live_data.json", {})
    status = load(ROOT / "data" / "status.json", {})
    yearly = load(ROOT / "config" / "yearly_data.json", {})
    changes = load(ROOT / "data" / "changes.json", [])
    va = load(ROOT / "config" / "va_opportunities.json", {})
    health = load(ROOT / "data" / "source_health.json", {})
    runlog = load(ROOT / "data" / "update_log.json", [])

    # The home care page and its downloads carry only home care data; HVAC and real
    # estate data go to their own folders (see build_industry.py).
    other = ("hvac_", "re_")
    hc_live = {k: v for k, v in live.items() if not k.startswith(other)}
    hc_yearly = {k: v for k, v in yearly.items() if not k.startswith(other)}
    hc_changes = [{"date": e["date"], "notes": [n for n in e.get("notes", []) if not n.startswith(("HVAC:", "Real estate:"))]}
                  for e in changes]
    hc_changes = [e for e in hc_changes if e["notes"]]
    hc_status = dict(status)
    if "sources" in hc_status:
        hc_status["sources"] = {k: v for k, v in status["sources"].items() if not k.startswith(other)}

    payload = {
        "live": hc_live,
        "status": hc_status,
        "yearly": hc_yearly,
        "changes": hc_changes,
        "va": va,
        "health": {k: v for k, v in health.items() if not k.startswith(other)},
        "runlog": [dict(r, checked=[k for k in r.get("checked", []) if not k.startswith(other)],
                        changed=[k for k in r.get("changed", []) if not k.startswith(other)],
                        failed={k: m for k, m in r.get("failed", {}).items() if not k.startswith(other)}) for r in runlog[:30]],
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    # Safe to embed inside <script>: escape the characters HTML could act on.
    blob = (json.dumps(payload, ensure_ascii=False)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))

    template = (ROOT / "templates" / "index.html").read_text()
    html = template.replace("/*__DATA__*/{}", blob)

    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    (out / "index.html").write_text(html)
    (out / ".nojekyll").write_text("")

    ces = (live.get("ces") or {}).get("observations", [])
    write_csv(out / "data" / "bls_home_health_jobs_monthly.csv", ces,
              ["month", "jobs_thousands", "preliminary"])
    elderly = (live.get("ces_elderly") or {}).get("observations", [])
    write_csv(out / "data" / "bls_nonmedical_home_care_jobs_monthly.csv", elderly,
              ["month", "jobs_thousands", "preliminary"])
    roles = (live.get("roles") or {}).get("roles", [])
    write_csv(out / "data" / "bls_office_roles_home_health.csv", roles,
              ["role", "soc", "employment", "hourly_median", "annual_median", "annual_mean"])
    states = (live.get("oews") or {}).get("states", [])
    write_csv(out / "data" / "bls_aide_wages_by_state.csv", states,
              ["state", "abbr", "fips", "employment", "annual_mean", "annual_median",
               "hourly_median", "location_quotient"])
    (out / "data" / "live_data.json").write_text(json.dumps(hc_live, indent=2) + "\n")
    (out / "data" / "yearly_data.json").write_text(json.dumps(hc_yearly, indent=2, ensure_ascii=False) + "\n")

    # HVAC and real estate pages (site/hvac/, site/real-estate/)
    build_industry.build_all(out, live, yearly, status, changes, payload["built_at"])
    return out / "index.html"


if __name__ == "__main__":
    print(f"Built {build()}")
