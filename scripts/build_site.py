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

    payload = {
        "live": live,
        "status": status,
        "yearly": yearly,
        "changes": changes,
        "va": va,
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
    shutil.copy(ROOT / "data" / "live_data.json", out / "data" / "live_data.json")
    shutil.copy(ROOT / "config" / "yearly_data.json", out / "data" / "yearly_data.json")

    # HVAC and real estate pages (site/hvac/, site/real-estate/)
    build_industry.build_all(out, live, yearly, status, changes, payload["built_at"])
    for ind, name in (("hvac", "hvac"), ("re", "real_estate")):
        jobs = live.get(f"{ind}_jobs") or {}
        for sid, s in (jobs.get("series") or {}).items():
            write_csv(out / "data" / f"bls_{name}_jobs_{sid}.csv", s.get("observations", []),
                      ["month", "jobs_thousands", "preliminary"])
        write_csv(out / "data" / f"bls_{name}_office_roles.csv", (live.get(f"{ind}_roles") or {}).get("roles", []),
                  ["soc", "employment", "hourly_median", "annual_mean"])
        write_csv(out / "data" / f"bls_{name}_by_state.csv", (live.get(f"{ind}_states") or {}).get("states", []),
                  ["state", "abbr", "fips", "employment", "annual_median", "hourly_median"])
    return out / "index.html"


if __name__ == "__main__":
    print(f"Built {build()}")
