#!/usr/bin/env python3
"""Fetch the latest home care figures from free official APIs.

Sources fetched automatically:
  * BLS Current Employment Statistics, series CES6562160001
    (jobs in home health care services, monthly, seasonally adjusted)
  * BLS Occupational Employment and Wage Statistics, SOC 31-1120
    (home health and personal care aides: employment and wages,
    national and every state plus DC)
  * Census Bureau population estimates (national population and 65+)

Rules this script follows:
  * Numbers are copied exactly as the agency publishes them. Nothing is
    estimated or filled in.
  * If a source fails or returns something that doesn't pass the sanity
    checks below, the previous data for that source is kept and the
    failure is recorded in data/status.json, which the page shows.

Usage:
  python scripts/fetch_data.py            # fetch and update data/live_data.json
  BLS_API_KEY=... python scripts/fetch_data.py   # recommended: higher BLS limits

Only the Python standard library is used.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIVE_PATH = ROOT / "data" / "live_data.json"
STATUS_PATH = ROOT / "data" / "status.json"

USER_AGENT = "ClearDesk-HomeCareStats/1.0 (+https://github.com)"
BLS_V1 = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_V2 = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

CES_SERIES = "CES6562160001"
CES_START_YEAR = 2020
OEWS_OCC = "311120"  # Home health and personal care aides

# OEWS data type codes (BLS series ID positions 24-25)
OEWS_TYPES = {
    "employment": "01",
    "hourly_mean": "03",
    "annual_mean": "04",
    "hourly_median": "08",
    "annual_p10": "11",
    "annual_median": "13",
    "annual_p90": "15",
    "location_quotient": "17",
}
OEWS_STATE_TYPES = ["employment", "annual_mean", "annual_median", "hourly_median", "location_quotient"]

STATES = [
    ("01", "AL", "Alabama"), ("02", "AK", "Alaska"), ("04", "AZ", "Arizona"),
    ("05", "AR", "Arkansas"), ("06", "CA", "California"), ("08", "CO", "Colorado"),
    ("09", "CT", "Connecticut"), ("10", "DE", "Delaware"), ("11", "DC", "District of Columbia"),
    ("12", "FL", "Florida"), ("13", "GA", "Georgia"), ("15", "HI", "Hawaii"),
    ("16", "ID", "Idaho"), ("17", "IL", "Illinois"), ("18", "IN", "Indiana"),
    ("19", "IA", "Iowa"), ("20", "KS", "Kansas"), ("21", "KY", "Kentucky"),
    ("22", "LA", "Louisiana"), ("23", "ME", "Maine"), ("24", "MD", "Maryland"),
    ("25", "MA", "Massachusetts"), ("26", "MI", "Michigan"), ("27", "MN", "Minnesota"),
    ("28", "MS", "Mississippi"), ("29", "MO", "Missouri"), ("30", "MT", "Montana"),
    ("31", "NE", "Nebraska"), ("32", "NV", "Nevada"), ("33", "NH", "New Hampshire"),
    ("34", "NJ", "New Jersey"), ("35", "NM", "New Mexico"), ("36", "NY", "New York"),
    ("37", "NC", "North Carolina"), ("38", "ND", "North Dakota"), ("39", "OH", "Ohio"),
    ("40", "OK", "Oklahoma"), ("41", "OR", "Oregon"), ("42", "PA", "Pennsylvania"),
    ("44", "RI", "Rhode Island"), ("45", "SC", "South Carolina"), ("46", "SD", "South Dakota"),
    ("47", "TN", "Tennessee"), ("48", "TX", "Texas"), ("49", "UT", "Utah"),
    ("50", "VT", "Vermont"), ("51", "VA", "Virginia"), ("53", "WA", "Washington"),
    ("54", "WV", "West Virginia"), ("55", "WI", "Wisconsin"), ("56", "WY", "Wyoming"),
]


class SourceError(Exception):
    """A source could not be fetched or its data failed a sanity check."""


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- HTTP

def _request(req: urllib.request.Request, attempts: int = 3) -> bytes:
    last = None
    for i in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.read()
        except (urllib.error.URLError, TimeoutError) as exc:  # network blips
            last = exc
            time.sleep(2 * (i + 1))
    raise SourceError(f"could not reach {req.full_url}: {last}")


def http_get(url: str) -> bytes:
    return _request(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))


def http_post_json(url: str, payload: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        method="POST",
    )
    return json.loads(_request(req).decode("utf-8"))


# ---------------------------------------------------------------- BLS

def bls_query(series_ids: list[str], start_year: int, end_year: int, api_key: str | None,
              post=http_post_json) -> dict[str, list[dict]]:
    """Return {series_id: [data points]} from the BLS Public Data API.

    Splits the request to stay inside the API's per-query limits
    (v1: 25 series and 10 years; v2 with a key: 50 series and 20 years).
    """
    max_series = 50 if api_key else 25
    max_years = 20 if api_key else 10
    url = BLS_V2 if api_key else BLS_V1
    out: dict[str, list[dict]] = {sid: [] for sid in series_ids}

    year_windows = []
    y = start_year
    while y <= end_year:
        year_windows.append((y, min(end_year, y + max_years - 1)))
        y += max_years

    for i in range(0, len(series_ids), max_series):
        chunk = series_ids[i:i + max_series]
        for (y0, y1) in year_windows:
            payload = {"seriesid": chunk, "startyear": str(y0), "endyear": str(y1)}
            if api_key:
                payload["registrationkey"] = api_key
            resp = post(url, payload)
            if resp.get("status") != "REQUEST_SUCCEEDED":
                msg = "; ".join(resp.get("message") or []) or resp.get("status", "unknown error")
                raise SourceError(f"BLS API: {msg}")
            for s in resp.get("Results", {}).get("series", []):
                out.setdefault(s["seriesID"], []).extend(s.get("data", []))
    return out


def _num(value) -> float | None:
    """BLS uses symbols such as '-', '*' or '#' for suppressed values."""
    try:
        return float(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return None


def fetch_ces(api_key: str | None, post=http_post_json, today: datetime | None = None) -> dict:
    today = today or datetime.now(timezone.utc)
    raw = bls_query([CES_SERIES], CES_START_YEAR, today.year, api_key, post=post)[CES_SERIES]
    obs = {}
    for p in raw:
        period = p.get("period", "")
        if not period.startswith("M") or period == "M13":
            continue
        v = _num(p.get("value"))
        if v is None:
            continue
        month = f"{p['year']}-{period[1:]}"
        codes = {f.get("code") for f in (p.get("footnotes") or []) if f}
        obs[month] = {"month": month, "jobs_thousands": v, "preliminary": "P" in codes}
    rows = [obs[k] for k in sorted(obs)]

    # Sanity checks: enough history, plausible values.
    if len(rows) < 24:
        raise SourceError(f"BLS returned only {len(rows)} months for {CES_SERIES}")
    bad = [r for r in rows if not (500 <= r["jobs_thousands"] <= 6000)]
    if bad:
        raise SourceError(f"implausible values in {CES_SERIES}: {bad[:3]}")
    return {
        "series_id": CES_SERIES,
        "title": "All employees, home health care services (thousands, seasonally adjusted)",
        "source_url": f"https://data.bls.gov/timeseries/{CES_SERIES}",
        "retrieved_at": now_iso(),
        "method": "BLS Public Data API",
        "observations": rows,
    }


def oews_series_id(area_type: str, area_code: str, datatype: str) -> str:
    sid = f"OEU{area_type}{area_code}000000{OEWS_OCC}{datatype}"
    assert len(sid) == 25, sid
    return sid


def fetch_oews(api_key: str | None, post=http_post_json, today: datetime | None = None) -> dict:
    today = today or datetime.now(timezone.utc)
    national_ids = {k: oews_series_id("N", "0000000", c) for k, c in OEWS_TYPES.items()}
    state_ids = {
        (fips, k): oews_series_id("S", f"{fips}00000", OEWS_TYPES[k])
        for fips, _, _ in STATES for k in OEWS_STATE_TYPES
    }
    all_ids = list(national_ids.values()) + list(state_ids.values())
    # OEWS publishes one estimate a year; the API returns the latest year it has.
    raw = bls_query(all_ids, today.year - 3, today.year, api_key, post=post)

    def latest(points):
        best = None
        for p in points:
            if not str(p.get("period", "")).startswith("A"):  # OEWS estimates use period A01
                continue
            if best is None or int(p["year"]) > int(best["year"]):
                best = p
        return best

    years = set()
    national = {}
    for key, sid in national_ids.items():
        p = latest(raw.get(sid, []))
        national[key] = _num(p["value"]) if p else None
        if p:
            years.add(int(p["year"]))

    states = []
    for fips, abbr, name in STATES:
        row = {"fips": fips, "abbr": abbr, "state": name}
        for key in OEWS_STATE_TYPES:
            p = latest(raw.get(state_ids[(fips, key)], []))
            row[key] = _num(p["value"]) if p else None
            if p:
                years.add(int(p["year"]))
        states.append(row)

    if not years:
        raise SourceError("BLS returned no OEWS estimates for SOC 31-1120")
    year = max(years)
    med = national.get("annual_median")
    if med is None or not (15000 <= med <= 150000):
        raise SourceError(f"implausible national median wage: {med}")
    if sum(1 for s in states if s["employment"]) < 45:
        raise SourceError("fewer than 45 states returned employment estimates")
    return {
        "year": year,
        "source_url": "https://www.bls.gov/oes/current/oes311120.htm",
        "retrieved_at": now_iso(),
        "method": "BLS Public Data API",
        "national": national,
        "states": states,
    }


# ---------------------------------------------------------------- Census

CENSUS_URL = ("https://www2.census.gov/programs-surveys/popest/datasets/"
              "2020-{v}/national/asrh/nc-est{v}-agesex-res.csv")


def parse_census_agesex(text: str, vintage: int) -> dict:
    """Parse NC-EST{vintage}-AGESEX-RES: rows by SEX and single year of AGE.

    SEX 0 is both sexes; AGE 999 is the total. Ages 65 and over are summed
    exactly as published (the top age group is open-ended).
    """
    col = f"POPESTIMATE{vintage}"
    reader = csv.DictReader(io.StringIO(text))
    if col not in (reader.fieldnames or []):
        raise SourceError(f"Census file has no {col} column")
    total = None
    over65 = 0
    seen65 = 0
    for r in reader:
        if str(r.get("SEX", "")).strip() != "0":
            continue
        age = int(str(r["AGE"]).strip())
        val = int(str(r[col]).strip())
        if age == 999:
            total = val
        elif age >= 65:
            over65 += val
            seen65 += 1
    if total is None or seen65 == 0:
        raise SourceError("Census file is missing the total or the 65+ ages")
    share = round(over65 / total * 100, 1)
    if not (250_000_000 <= total <= 450_000_000) or not (10 <= share <= 35):
        raise SourceError(f"implausible Census values: total={total}, 65+ share={share}")
    return {"total_population": total, "population_65_plus": over65, "share_65_plus_pct": share}


def fetch_census(get=http_get, today: datetime | None = None) -> dict:
    today = today or datetime.now(timezone.utc)
    errors = []
    # A vintage is named for the July it estimates and is fully released the next June.
    for vintage in (today.year, today.year - 1, today.year - 2):
        url = CENSUS_URL.format(v=vintage)
        try:
            text = get(url).decode("utf-8-sig")
            parsed = parse_census_agesex(text, vintage)
        except SourceError as exc:
            errors.append(f"V{vintage}: {exc}")
            continue
        return {
            "vintage": vintage,
            "reference_date": f"July 1, {vintage}",
            "source_url": url,
            "retrieved_at": now_iso(),
            "method": f"Census Bureau file NC-EST{vintage}-AGESEX-RES (65+ is the sum of ages 65 and over)",
            **parsed,
        }
    raise SourceError("no Census vintage could be read: " + " | ".join(errors))


# ---------------------------------------------------------------- main

def _is_newer(new: dict, old: dict | None, key: str) -> bool:
    """Never replace data with an older edition."""
    if not old:
        return True
    if key == "ces":
        old_last = (old.get("observations") or [{}])[-1].get("month", "")
        new_last = (new.get("observations") or [{}])[-1].get("month", "")
        return new_last >= old_last
    if key == "oews":
        return int(new.get("year") or 0) >= int(old.get("year") or 0)
    if key == "census":
        return int(new.get("vintage") or 0) >= int(old.get("vintage") or 0)
    return True


def _comparable(d: dict | None) -> str:
    d = dict(d or {})
    d.pop("retrieved_at", None)
    return json.dumps(d, sort_keys=True)


def run(fetchers: dict, live_path: Path = LIVE_PATH, status_path: Path = STATUS_PATH) -> dict:
    live = json.loads(live_path.read_text()) if live_path.exists() else {}
    status = {}
    for key, fn in fetchers.items():
        checked = now_iso()
        try:
            new = fn()
            if not _is_newer(new, live.get(key), key):
                raise SourceError("source returned an older edition than the one on the page")
            changed = _comparable(new) != _comparable(live.get(key))
            if changed:
                live[key] = new
            status[key] = {"ok": True, "checked_at": checked, "changed": changed,
                           "message": "Updated with new data" if changed else "No new data"}
        except Exception as exc:  # keep the previous data, report the problem
            status[key] = {"ok": False, "checked_at": checked, "changed": False,
                           "message": f"Kept previous data: {exc}"}
        print(f"[{key}] {status[key]['message']}")

    live.pop("status", None)
    live_path.write_text(json.dumps(live, indent=2) + "\n")
    status_path.write_text(json.dumps({"run_at": now_iso(), "sources": status}, indent=2) + "\n")
    return status


def main() -> int:
    key = os.environ.get("BLS_API_KEY") or None
    status = run({
        "ces": lambda: fetch_ces(key),
        "oews": lambda: fetch_oews(key),
        "census": fetch_census,
    })
    # Fail the job only if every source failed, so the site still deploys otherwise.
    return 0 if any(s["ok"] for s in status.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
