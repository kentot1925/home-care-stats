#!/usr/bin/env python3
"""Fetch the latest home care figures from free official APIs.

Sources fetched automatically:
  * BLS Current Employment Statistics, series CES6562160001
    (jobs in home health care services, monthly, seasonally adjusted)
  * BLS Occupational Employment and Wage Statistics, SOC 31-1120
    (home health and personal care aides: employment and wages,
    national and every state plus DC)
  * BLS Current Employment Statistics, series CES6562412001
    (jobs in services for the elderly and persons with disabilities)
  * BLS OEWS for office roles at home health care services firms (NAICS 621600)
  * Census Bureau population estimates (national population and 65+)
  * For the HVAC and real estate pages: CES jobs, OEWS office-role pay by
    industry, and OEWS pay for HVAC technicians and real estate sales agents
    by state (see INDUSTRIES)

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
import zipfile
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
HEALTH_PATH = ROOT / "data" / "source_health.json"   # per-source history, kept in the repository
RUNLOG_PATH = ROOT / "data" / "update_log.json"      # one line per run, newest first
CHANGES_PATH = ROOT / "data" / "changes.json"

USER_AGENT = "ClearDesk-HomeCareStats/1.0 (+https://github.com)"
BLS_V1 = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_V2 = "https://api.bls.gov/publicAPI/v2/timeseries/data/"

CES_SERIES = "CES6562160001"            # Home health care services (NAICS 6216)
CES_ELDERLY_SERIES = "CES6562412001"    # Services for the elderly and persons with disabilities (NAICS 62412)
CES_TITLES = {
    CES_SERIES: "All employees, home health care services (thousands, seasonally adjusted)",
    CES_ELDERLY_SERIES: "All employees, services for the elderly and persons with disabilities (thousands, seasonally adjusted)",
}
CES_START_YEAR = 2020

# Office roles at home health care services firms (OEWS industry 621600).
ROLE_INDUSTRY = "621600"
ROLES = [
    ("436013", "Medical secretaries and administrative assistants"),
    ("433021", "Billing and posting clerks"),
    ("434051", "Customer service representatives"),
    ("434171", "Receptionists and information clerks"),
    ("292072", "Medical records specialists"),
    ("439061", "Office clerks, general"),
    ("431011", "First-line supervisors of office and administrative support workers"),
]
ROLE_TYPES = ["employment", "hourly_median", "annual_median", "annual_mean"]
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


def fetch_ces(api_key: str | None, post=http_post_json, today: datetime | None = None,
              series_id: str = CES_SERIES) -> dict:
    today = today or datetime.now(timezone.utc)
    raw = bls_query([series_id], CES_START_YEAR, today.year, api_key, post=post).get(series_id, [])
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
        raise SourceError(f"BLS returned only {len(rows)} months for {series_id}")
    bad = [r for r in rows if not (500 <= r["jobs_thousands"] <= 8000)]
    if bad:
        raise SourceError(f"implausible values in {series_id}: {bad[:3]}")
    return {
        "series_id": series_id,
        "title": CES_TITLES.get(series_id, series_id),
        "source_url": f"https://data.bls.gov/timeseries/{series_id}",
        "retrieved_at": now_iso(),
        "method": "BLS Public Data API",
        "observations": rows,
    }


def oews_series_id(area_type: str, area_code: str, datatype: str, occ: str = OEWS_OCC) -> str:
    sid = f"OEU{area_type}{area_code}000000{occ}{datatype}"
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


def fetch_roles(api_key: str | None, post=http_post_json, today: datetime | None = None) -> dict:
    """Employment and pay for office roles at home health care services firms (OEWS, NAICS 621600)."""
    today = today or datetime.now(timezone.utc)
    ids = {(soc, k): f"OEUN0000000{ROLE_INDUSTRY}{soc}{OEWS_TYPES[k]}" for soc, _ in ROLES for k in ROLE_TYPES}
    for sid in ids.values():
        assert len(sid) == 25, sid
    raw = bls_query(list(ids.values()), today.year - 3, today.year, api_key, post=post)
    years, rows = set(), []
    for soc, name in ROLES:
        row = {"soc": f"{soc[:2]}-{soc[2:]}", "role": name}
        for k in ROLE_TYPES:
            pts = [p for p in raw.get(ids[(soc, k)], []) if str(p.get("period", "")).startswith("A")]
            p = max(pts, key=lambda x: int(x["year"])) if pts else None
            row[k] = _num(p["value"]) if p else None
            if p:
                years.add(int(p["year"]))
        rows.append(row)
    if not years:
        raise SourceError("BLS returned no OEWS estimates for office roles in home health care services")
    medians = [r["hourly_median"] for r in rows if r["hourly_median"] is not None]
    if len(medians) < 3 or not all(8 <= m <= 100 for m in medians):
        raise SourceError(f"implausible or missing office-role wages: {medians}")
    return {
        "year": max(years),
        "industry": "Home health care services (NAICS 6216)",
        "source_url": "https://www.bls.gov/oes/current/naics4_621600.htm",
        "retrieved_at": now_iso(),
        "method": "BLS Public Data API, OEWS industry-specific estimates",
        "roles": rows,
    }



# ---------------------------------------------------------------- other industries (HVAC, real estate)

INDUSTRIES = {
    "hvac": {
        "ces": [
            ("CES2023822001", "Plumbing, heating, and air-conditioning contractors"),
        ],
        "naics": "238220",
        "naics_title": "Plumbing, heating, and air-conditioning contractors (NAICS 238220)",
        "roles": ["439061", "433031", "436014", "131051", "434051", "435032", "431011",
                  "434171", "433021", "433051", "439021", "434161"],
        "state_occ": ("499021", "Heating, air conditioning, and refrigeration mechanics and installers"),
        "qcew": ("23822", "Plumbing, heating, and air-conditioning contractors (NAICS 23822)"),
        "ppi": [("PCU23822X23822X", "Plumbing, heating, and air-conditioning contractors, nonresidential building work")],
    },
    "re": {
        "ces": [
            ("CES5553100001", "Real estate"),
            ("CES5553110001", "Lessors of real estate"),
            ("CES5553120001", "Offices of real estate agents and brokers"),
            ("CES5553130001", "Activities related to real estate"),
            ("CES5553131101", "Residential property managers"),
            ("CES5553131201", "Nonresidential property managers"),
        ],
        "naics": "531000",
        "naics_title": "Real estate (NAICS 531)",
        "roles": ["439061", "436014", "433031", "434051", "434171", "431011", "436011",
                  "434131", "433021", "433051", "439021", "119141", "419022", "419021"],
        "state_occ": ("419022", "Real estate sales agents"),
        "qcew": ("531", "Real estate (NAICS 531)"),
        "ppi": [("PCU531210531210", "Offices of real estate agents and brokers"),
                ("PCU531311531311", "Residential property managers"),
                ("PCU531120531120", "Lessors of nonresidential buildings")],
    },
}
STATE_TYPES_SHORT = ["employment", "annual_median", "annual_mean", "location_quotient"]
NATIONAL_TYPES_SHORT = ["employment", "annual_median", "hourly_median", "annual_mean", "annual_p10", "annual_p90"]
SCHEMA = {"hvac_states": 2, "re_states": 2}   # bump to refetch a weekly source after its fields change


def _parse_ces_points(raw: list[dict]) -> list[dict]:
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
    return [obs[k] for k in sorted(obs)]


def fetch_ces_group(series: list[tuple[str, str]], api_key: str | None, post=http_post_json,
                    today: datetime | None = None) -> dict:
    """Several CES series in one request. The first series is required; the rest are optional."""
    today = today or datetime.now(timezone.utc)
    raw = bls_query([sid for sid, _ in series], CES_START_YEAR, today.year, api_key, post=post)
    out = {}
    for i, (sid, title) in enumerate(series):
        rows = _parse_ces_points(raw.get(sid, []))
        ok = len(rows) >= 24 and all(10 <= r["jobs_thousands"] <= 20000 for r in rows)
        if not ok:
            if i == 0:
                raise SourceError(f"BLS returned no usable data for {sid}")
            continue
        out[sid] = {"title": title, "source_url": f"https://data.bls.gov/timeseries/{sid}", "observations": rows}
    main = series[0][0]
    return {"main": main, "series": out, "observations": out[main]["observations"],
            "retrieved_at": now_iso(), "method": "BLS Public Data API (CES, seasonally adjusted)"}


ROLE_TYPES_SHORT = ["employment", "hourly_median", "annual_mean"]


def fetch_industry_roles(naics: str, socs: list[str], naics_title: str, api_key: str | None,
                         post=http_post_json, today: datetime | None = None) -> dict:
    """OEWS employment and pay for chosen occupations inside one industry (national)."""
    today = today or datetime.now(timezone.utc)
    ids = {(soc, k): f"OEUN0000000{naics}{soc}{OEWS_TYPES[k]}" for soc in socs for k in ROLE_TYPES_SHORT}
    for sid in ids.values():
        assert len(sid) == 25, sid
    raw = bls_query(list(ids.values()), today.year - 3, today.year, api_key, post=post)
    years, rows = set(), []
    for soc in socs:
        row = {"soc": f"{soc[:2]}-{soc[2:]}"}
        for k in ROLE_TYPES_SHORT:
            pts = [p for p in raw.get(ids[(soc, k)], []) if str(p.get("period", "")).startswith("A")]
            p = max(pts, key=lambda x: int(x["year"])) if pts else None
            row[k] = _num(p["value"]) if p else None
            if p:
                years.add(int(p["year"]))
        rows.append(row)
    if not years:
        raise SourceError(f"BLS returned no OEWS estimates for industry {naics}")
    medians = [r["hourly_median"] for r in rows if r["hourly_median"] is not None]
    if len(medians) < 3 or not all(8 <= m <= 150 for m in medians):
        raise SourceError(f"implausible or missing wages for industry {naics}: {medians}")
    return {"year": max(years), "industry": naics_title,
            "source_url": f"https://data.bls.gov/oes/#/industry/{naics}",
            "retrieved_at": now_iso(), "method": "BLS Public Data API, OEWS industry-specific estimates",
            "roles": rows}


def fetch_occ_states(occ: str, occ_title: str, api_key: str | None, post=http_post_json,
                     today: datetime | None = None) -> dict:
    """OEWS employment and pay for one occupation, national and every state (all industries)."""
    today = today or datetime.now(timezone.utc)
    nat = {k: oews_series_id("N", "0000000", OEWS_TYPES[k], occ) for k in NATIONAL_TYPES_SHORT}
    st = {(fips, k): oews_series_id("S", f"{fips}00000", OEWS_TYPES[k], occ)
          for fips, _, _ in STATES for k in STATE_TYPES_SHORT}
    raw = bls_query(list(nat.values()) + list(st.values()), today.year - 3, today.year, api_key, post=post)

    def latest(points):
        pts = [p for p in points if str(p.get("period", "")).startswith("A")]
        return max(pts, key=lambda x: int(x["year"])) if pts else None

    years = set()
    national = {}
    for k, sid in nat.items():
        p = latest(raw.get(sid, []))
        national[k] = _num(p["value"]) if p else None
        if p:
            years.add(int(p["year"]))
    states = []
    for fips, abbr, name in STATES:
        row = {"fips": fips, "abbr": abbr, "state": name}
        for k in STATE_TYPES_SHORT:
            p = latest(raw.get(st[(fips, k)], []))
            row[k] = _num(p["value"]) if p else None
            if p:
                years.add(int(p["year"]))
        states.append(row)
    if not years:
        raise SourceError(f"BLS returned no OEWS estimates for SOC {occ}")
    med = national.get("annual_median")
    if med is None or not (15000 <= med <= 250000):
        raise SourceError(f"implausible national median wage for {occ}: {med}")
    if sum(1 for s in states if s["employment"]) < 40:
        raise SourceError(f"fewer than 40 states returned employment for {occ}")
    return {"schema": 2, "year": max(years), "occupation": occ_title, "soc": f"{occ[:2]}-{occ[2:]}",
            "source_url": f"https://www.bls.gov/oes/current/oes{occ}.htm",
            "retrieved_at": now_iso(), "method": "BLS Public Data API", "national": national, "states": states}


QCEW_URL = "https://data.bls.gov/cew/data/api/{year}/a/industry/{code}.csv"
QCEW_FIELDS = {
    "establishments": "annual_avg_estabs", "employment": "annual_avg_emplvl",
    "total_wages": "total_annual_wages", "avg_annual_pay": "avg_annual_pay",
    "lq_employment": "lq_annual_avg_emplvl",
    "estab_chg": "oty_annual_avg_estabs_chg", "estab_pct_chg": "oty_annual_avg_estabs_pct_chg",
    "employment_chg": "oty_annual_avg_emplvl_chg", "employment_pct_chg": "oty_annual_avg_emplvl_pct_chg",
    "wages_pct_chg": "oty_total_annual_wages_pct_chg", "pay_pct_chg": "oty_avg_annual_pay_pct_chg",
}


def parse_qcew(text: str) -> dict:
    """Private-sector annual averages for the U.S. and each state from a QCEW industry slice."""
    fips = {f"{f}000": (abbr, name) for f, abbr, name in STATES}
    us, states = None, []
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("own_code") != "5" or r.get("size_code", "0") != "0":
            continue
        hidden = r.get("disclosure_code") == "N"
        row = {k: (None if hidden else _num(r.get(col))) for k, col in QCEW_FIELDS.items()}
        if r["area_fips"] == "US000":
            us = dict(row, year=int(r["year"]))
        elif r["area_fips"] in fips:
            abbr, name = fips[r["area_fips"]]
            states.append(dict(row, fips=r["area_fips"][:2], abbr=abbr, state=name))
    if not us or not us.get("establishments"):
        raise SourceError("QCEW file has no U.S. private-sector row")
    return {"us": us, "states": states}


def fetch_qcew(code: str, title: str, get=http_get, today: datetime | None = None) -> dict:
    today = today or datetime.now(timezone.utc)
    errors = []
    for year in (today.year - 1, today.year - 2):  # annual averages come out about nine months after the year
        url = QCEW_URL.format(year=year, code=code)
        try:
            parsed = parse_qcew(get(url).decode("utf-8-sig"))
        except SourceError as exc:
            errors.append(f"{year}: {exc}")
            continue
        if len([s for s in parsed["states"] if s.get("employment")]) < 40:
            errors.append(f"{year}: too few states")
            continue
        return {"year": year, "industry": title, "code": code, "source_url": f"https://data.bls.gov/cew/apps/data_views/data_views.htm#tab=Tables",
                "data_url": url, "retrieved_at": now_iso(), "method": "BLS QCEW open data files (private sector, annual averages)", **parsed}
    raise SourceError("no QCEW annual file could be read: " + " | ".join(errors))


def fetch_ppi(series: list[tuple[str, str]], api_key: str | None, post=http_post_json,
              today: datetime | None = None) -> dict:
    """Producer Price Index series (monthly, not seasonally adjusted)."""
    today = today or datetime.now(timezone.utc)
    raw = bls_query([sid for sid, _ in series], today.year - 4, today.year, api_key, post=post)
    out = {}
    for sid, title in series:
        rows = []
        for p in raw.get(sid, []):
            per = p.get("period", "")
            v = _num(p.get("value"))
            if not per.startswith("M") or per == "M13" or v is None:
                continue
            codes = {f.get("code") for f in (p.get("footnotes") or []) if f}
            rows.append({"month": f"{p['year']}-{per[1:]}", "index": v, "preliminary": "P" in codes})
        rows.sort(key=lambda r: r["month"])
        if len(rows) >= 13 and all(10 <= r["index"] <= 2000 for r in rows):
            out[sid] = {"title": title, "source_url": f"https://data.bls.gov/timeseries/{sid}", "observations": rows}
    if not out:
        raise SourceError("BLS returned no usable PPI data")
    first = next(iter(out.values()))
    return {"series": out, "observations": first["observations"], "retrieved_at": now_iso(),
            "method": "BLS Public Data API (Producer Price Index, not seasonally adjusted)"}


# ---------------------------------------------------------------- CMS NHE Table 14 (home health by payer)

NHE_TABLES_URL = "https://www.cms.gov/files/zip/nhe-tables.zip"
NHE_T14_NAME = "Table 14 Home Health Care Expenditures.xlsx"
NHE_PAYERS = ["total", "out_of_pocket", "health_insurance", "private_insurance", "medicare", "medicaid",
              "other_insurance", "other_third_party"]


def _xlsx_rows(data: bytes) -> list[list]:
    """Read the first sheet of an .xlsx file with the standard library only."""
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    z = zipfile.ZipFile(io.BytesIO(data))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    sheet = sorted(n for n in z.namelist() if n.startswith("xl/worksheets/sheet"))[0]
    rows = []
    for row in ET.fromstring(z.read(sheet)).iter("{%s}row" % ns["m"]):
        vals = []
        for c in row.findall("m:c", ns):
            v = c.find("m:v", ns)
            if v is None:
                t = c.find("m:is/m:t", ns)
                vals.append(t.text if t is not None else None)
            elif c.get("t") == "s":
                vals.append(shared[int(v.text)])
            else:
                vals.append(_num(v.text) if c.get("t") != "str" else v.text)
        rows.append(vals)
    return rows


def parse_nhe_t14(data: bytes) -> dict:
    rows = _xlsx_rows(data)
    title = next((str(r[0]) for r in rows if r and r[0] and "Table 14" in str(r[0])), "")
    section, levels, dist = None, {}, {}
    for r in rows:
        vals = [v for v in r if v not in (None, "", " ")]
        if not vals:
            continue
        first = str(vals[0])
        if first.startswith("Amount in Billions"):
            section = "levels"; continue
        if first.startswith("Average Annual Percent Change"):
            section = "growth"; continue
        if first.startswith("Percent Distribution"):
            section = "dist"; continue
        if section in ("levels", "dist") and isinstance(vals[0], (int, float)) and 1960 <= vals[0] <= 2100 and len(vals) >= 9:
            row = dict(zip(NHE_PAYERS, [float(v) for v in vals[1:9]]))
            (levels if section == "levels" else dist)[int(vals[0])] = row
    if not levels:
        raise SourceError("NHE Table 14: no spending rows found")
    last = max(levels)
    if not (50 <= levels[last]["total"] <= 2000):
        raise SourceError(f"NHE Table 14: implausible {last} total {levels[last]['total']}")
    if last in dist and abs(sum(dist[last][k] for k in ("out_of_pocket", "health_insurance", "other_third_party")) - 100) > 1.5:
        raise SourceError("NHE Table 14: payer shares don't add to 100%")
    return {"title": " ".join(title.split()), "latest_year": last,
            "levels": [dict(year=y, **levels[y]) for y in sorted(levels)],
            "distribution": [dict(year=y, **dist[y]) for y in sorted(dist) if y >= 1980]}


def fetch_nhe_t14(get=http_get) -> dict:
    z = zipfile.ZipFile(io.BytesIO(get(NHE_TABLES_URL)))
    name = next((n for n in z.namelist() if n.split("/")[-1].startswith("Table 14")), None)
    if not name:
        raise SourceError("NHE tables file has no Table 14")
    out = parse_nhe_t14(z.read(name))
    return dict(out, source_url="https://www.cms.gov/data-research/statistics-trends-and-reports/national-health-expenditure-data/historical",
                data_url=NHE_TABLES_URL, retrieved_at=now_iso(),
                method="CMS Office of the Actuary, National Health Expenditure Accounts, Table 14 (downloaded automatically)")


HC_QCEW = [("6216", "Home health care services (NAICS 6216)"),
           ("62412", "Services for the elderly and persons with disabilities (NAICS 62412)")]


def fetch_hc_qcew(get=http_get, today: datetime | None = None) -> dict:
    out = {}
    for code, title in HC_QCEW:
        d = fetch_qcew(code, title, get=get, today=today)
        out[code] = {"year": d["year"], "industry": title, "us": d["us"], "data_url": d["data_url"]}
    return {"year": max(v["year"] for v in out.values()), "industries": out, "retrieved_at": now_iso(),
            "method": "BLS QCEW open data files (private sector, annual averages)"}


# ---------------------------------------------------------------- office-role pay for the VA opportunity matrix

WF_INDUSTRIES = {"000000": "All industries", "621600": "Home health care services", "624120": "Services for the elderly and persons with disabilities"}
WF_OCCS = ["000000", "430000", "311120", "436013", "434051", "435032", "434161", "433021", "433031",
           "436014", "439061", "434171", "431011", "292072", "131071", "434111", "439041",
           "433051", "131161", "273031"]
WF_TYPES = ["employment", "hourly_median", "annual_median"]


def fetch_workforce_occ(api_key: str | None, post=http_post_json, today: datetime | None = None) -> dict:
    """OEWS employment and median pay for caregiver and office occupations, in home care industries and all industries."""
    today = today or datetime.now(timezone.utc)
    ids = {(ind, occ, k): f"OEUN0000000{ind}{occ}{OEWS_TYPES[k]}"
           for ind in WF_INDUSTRIES for occ in WF_OCCS for k in WF_TYPES}
    raw = bls_query(list(ids.values()), today.year - 3, today.year, api_key, post=post)
    years, out = set(), {}
    for (ind, occ, k), sid in ids.items():
        pts = [p for p in raw.get(sid, []) if str(p.get("period", "")).startswith("A")]
        p = max(pts, key=lambda x: int(x["year"])) if pts else None
        if p:
            years.add(int(p["year"]))
        out.setdefault(f"{occ[:2]}-{occ[2:]}", {}).setdefault(ind, {})[k] = _num(p["value"]) if p else None
    if not years:
        raise SourceError("BLS returned no OEWS estimates for the workforce tables")
    aide = out.get("31-1120", {}).get("000000", {})
    if not aide.get("employment") or not (8 <= (aide.get("hourly_median") or 0) <= 60):
        raise SourceError(f"implausible aide figures: {aide}")
    return {"year": max(years), "industries": WF_INDUSTRIES, "occupations": out,
            "source_url": "https://www.bls.gov/oes/", "retrieved_at": now_iso(),
            "method": "BLS Public Data API, OEWS national and industry-specific estimates"}


def industry_fetchers(key: str | None) -> dict:
    f = {}
    for ind, cfg in INDUSTRIES.items():
        f[f"{ind}_jobs"] = (lambda c=cfg: fetch_ces_group(c["ces"], key))
        f[f"{ind}_roles"] = (lambda c=cfg: fetch_industry_roles(c["naics"], c["roles"], c["naics_title"], key))
        f[f"{ind}_states"] = (lambda c=cfg: fetch_occ_states(c["state_occ"][0], c["state_occ"][1], key))
        f[f"{ind}_qcew"] = (lambda c=cfg: fetch_qcew(c["qcew"][0], c["qcew"][1]))
        f[f"{ind}_ppi"] = (lambda c=cfg: fetch_ppi(c["ppi"], key))
    return f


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
    if key.startswith("ces") or key.endswith(("_jobs", "_ppi")):
        old_last = (old.get("observations") or [{}])[-1].get("month", "")
        new_last = (new.get("observations") or [{}])[-1].get("month", "")
        return new_last >= old_last
    if key == "nhe_t14":
        return int(new.get("latest_year") or 0) >= int(old.get("latest_year") or 0)
    if key in ("oews", "roles", "workforce_occ") or key.endswith(("_roles", "_states", "_qcew")):
        return int(new.get("year") or 0) >= int(old.get("year") or 0)
    if key == "census":
        return int(new.get("vintage") or 0) >= int(old.get("vintage") or 0)
    return True


def _comparable(d: dict | None) -> str:
    d = dict(d or {})
    d.pop("retrieved_at", None)
    return json.dumps(d, sort_keys=True)


MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
LABELS = {"ces": "Home health care jobs", "ces_elderly": "Non-medical home care jobs",
          "oews": "Aide pay and headcount", "roles": "Office-role pay", "census": "Population",
          "hvac_jobs": "HVAC: plumbing, heating and A/C contractor jobs", "hvac_roles": "HVAC: office-role pay",
          "hvac_states": "HVAC: technicians by state", "re_jobs": "Real estate: jobs",
          "re_roles": "Real estate: office-role pay", "re_states": "Real estate: sales agents by state",
          "nhe_t14": "Home health spending by payer (CMS)", "workforce_occ": "Workforce pay by occupation", "hc_qcew": "Home care business counts",
          "hvac_qcew": "HVAC: business counts and wages", "hvac_ppi": "HVAC: contractor prices",
          "re_qcew": "Real estate: business counts and wages", "re_ppi": "Real estate: service prices"}


def _month(ym: str) -> str:
    y, m = ym.split("-")
    return f"{MONTHS[int(m) - 1]} {y}"


def describe_changes(key: str, old: dict | None, new: dict) -> list[str]:
    """Plain-English notes on what changed, using only the published numbers."""
    label = LABELS.get(key, key)
    if not old:
        if (key.startswith("ces") or key.endswith("_jobs")) and new.get("observations"):
            r = new["observations"][-1]
            return [f"{label}: series added; {_month(r['month'])} stands at {round(r['jobs_thousands'] * 1000):,}"]
        if key.endswith("_qcew") and new.get("year"):
            return [f"{label}: {new['year']} annual averages added"]
        if key.endswith("_ppi"):
            return [f"{label}: series added"]
        if key == "workforce_occ" and new.get("year"):
            return [f"{label}: May {new['year']} estimates added"]
        if key == "nhe_t14" and new.get("levels"):
            r = new["levels"][-1]
            return [f"{label}: {r['year']} data added; spending {r['total']:,.1f} billion dollars"]
        if (key in ("oews", "roles") or key.endswith(("_roles", "_states"))) and new.get("year"):
            return [f"{label}: May {new['year']} estimates added"]
        return [f"{label}: data added"]
    notes = []
    if key.startswith("ces") or key.endswith("_jobs"):
        o = {r["month"]: r["jobs_thousands"] for r in old.get("observations", [])}
        n = {r["month"]: r["jobs_thousands"] for r in new.get("observations", [])}
        for m in sorted(set(n) - set(o)):
            prev = n.get(sorted(k for k in n if k < m)[-1]) if any(k < m for k in n) else None
            delta = ""
            if prev is not None:
                sign = "+" if n[m] >= prev else "\u2212"
                delta = f" ({sign}{abs(round((n[m] - prev) * 1000)):,} from the month before)"
            notes.append(f"{label}: {_month(m)} added, {round(n[m] * 1000):,}{delta}")
        for m in sorted(set(n) & set(o), reverse=True):
            if n[m] != o[m]:
                notes.append(f"{label}: {_month(m)} revised from {round(o[m] * 1000):,} to {round(n[m] * 1000):,}")
    elif key.endswith("_ppi"):
        o = {r["month"] for r in old.get("observations", [])}
        for r in new.get("observations", []):
            if r["month"] not in o:
                notes.append(f"{label}: {_month(r['month'])} added")
    elif key == "nhe_t14":
        if new.get("latest_year") != old.get("latest_year"):
            r = new["levels"][-1]
            notes.append(f"{label}: {r['year']} data added; spending {r['total']:,.1f} billion dollars")
        else:
            notes.append(f"{label}: CMS revised its figures")
    elif key.endswith("_qcew"):
        notes.append(f"{label}: {new.get('year')} annual averages" + (" replace " + str(old.get("year")) if new.get("year") != old.get("year") else " revised"))
    elif key in ("oews", "roles", "workforce_occ") or key.endswith(("_roles", "_states")):
        if new.get("year") != old.get("year"):
            notes.append(f"{label}: May {new.get('year')} estimates replace May {old.get('year')}")
        else:
            notes.append(f"{label}: BLS updated its May {new.get('year')} estimates")
    elif key == "census":
        if new.get("vintage") != old.get("vintage"):
            notes.append(f"{label}: Vintage {new.get('vintage')} estimates replace Vintage {old.get('vintage')}")
        else:
            notes.append(f"{label}: Census updated its Vintage {new.get('vintage')} estimates")
    return notes or [f"{label}: updated"]


def record_health(status: dict, run_at: str, health_path: Path = HEALTH_PATH, runlog_path: Path = RUNLOG_PATH,
                  event: str = "") -> dict:
    """Keep a per-source history (last success, last change, failures in a row) and a run log.
    The page shows both; scripts/notify_failures.py opens a GitHub issue when a source keeps failing."""
    health = json.loads(health_path.read_text()) if health_path.exists() else {}
    for key, st in status.items():
        h = health.setdefault(key, {"last_ok": None, "last_changed": None, "last_failed": None, "last_error": None, "fail_streak": 0})
        if st.get("skipped"):
            continue
        if st["ok"]:
            h["last_ok"] = st["checked_at"]
            h["fail_streak"] = 0
            if st.get("changed"):
                h["last_changed"] = st["checked_at"]
        else:
            h["last_failed"] = st["checked_at"]
            h["last_error"] = st["message"]
            h["fail_streak"] = int(h.get("fail_streak") or 0) + 1
    health_path.write_text(json.dumps(health, indent=2, sort_keys=True) + "\n")
    log = json.loads(runlog_path.read_text()) if runlog_path.exists() else []
    log.insert(0, {"run_at": run_at, "event": event,
                   "checked": sorted(k for k, st in status.items() if not st.get("skipped")),
                   "changed": sorted(k for k, st in status.items() if st.get("changed")),
                   "failed": {k: st["message"] for k, st in status.items() if not st["ok"]},
                   "skipped": len([1 for st in status.values() if st.get("skipped")])})
    runlog_path.write_text(json.dumps(log[:120], indent=1) + "\n")
    return health


def run(fetchers: dict, live_path: Path = LIVE_PATH, status_path: Path = STATUS_PATH,
        changes_path: Path = CHANGES_PATH, skip: set | None = None,
        health_path: Path | None = None, runlog_path: Path | None = None) -> dict:
    live = json.loads(live_path.read_text()) if live_path.exists() else {}
    status, notes = {}, []
    skip = skip or set()
    for key, fn in fetchers.items():
        checked = now_iso()
        if key in skip:
            status[key] = {"ok": True, "checked_at": None, "changed": False, "skipped": True,
                           "message": "Published yearly; checked once a week"}
            print(f"[{key}] skipped (weekly source)")
            continue
        try:
            new = fn()
            if not _is_newer(new, live.get(key), key):
                raise SourceError("source returned an older edition than the one on the page")
            changed = _comparable(new) != _comparable(live.get(key))
            if changed:
                notes += describe_changes(key, live.get(key), new)
                live[key] = new
            status[key] = {"ok": True, "checked_at": checked, "changed": changed,
                           "message": "Updated with new data" if changed else "No new data"}
        except Exception as exc:  # keep the previous data, report the problem
            status[key] = {"ok": False, "checked_at": checked, "changed": False,
                           "message": f"Kept previous data: {exc}"}
        print(f"[{key}] {status[key]['message']}")

    live.pop("status", None)
    live_path.write_text(json.dumps(live, indent=2) + "\n")
    run_at = now_iso()
    status_path.write_text(json.dumps({"run_at": run_at, "sources": status}, indent=2) + "\n")
    if health_path and runlog_path:
        record_health(status, run_at, health_path, runlog_path, os.environ.get("GITHUB_EVENT_NAME", ""))
    if notes:
        log = json.loads(changes_path.read_text()) if changes_path.exists() else []
        today = now_iso()[:10]
        if log and log[0].get("date") == today:
            log[0]["notes"] = notes + log[0]["notes"]  # one entry per day
        else:
            log.insert(0, {"date": today, "notes": notes})
        changes_path.write_text(json.dumps(log[:24], indent=2) + "\n")
    return status


# Sources published once a year, checked once a week on the weekday given (0 = Monday).
# They are spread over the week so no day goes over the BLS API's 25 daily
# requests for users without a key.
WEEKLY = {"oews": 0, "roles": 0, "census": 0, "nhe_t14": 0, "hc_qcew": 0, "workforce_occ": 3,
          "hvac_roles": 1, "hvac_states": 1, "hvac_qcew": 1,
          "re_roles": 2, "re_states": 2, "re_qcew": 2}


def weekly_skip(scheduled: bool, weekday: int, live: dict) -> set:
    """Scheduled runs check a weekly source on its day. Every run also fetches a weekly
    source that has no data yet or whose fields have changed (SCHEMA)."""
    current = {k for k in WEEKLY if live.get(k) and (live[k].get("schema") or 1) >= SCHEMA.get(k, 1)}
    if scheduled:
        # Missing or outdated sources are fetched on the next run, not just on their weekday.
        return {k for k, day in WEEKLY.items() if day != weekday and k in current}
    return current


def main() -> int:
    key = os.environ.get("BLS_API_KEY") or None
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    live = json.loads(LIVE_PATH.read_text()) if LIVE_PATH.exists() else {}
    skip = weekly_skip(scheduled, datetime.now(timezone.utc).weekday(), live)
    status = run({
        "ces": lambda: fetch_ces(key),
        "ces_elderly": lambda: fetch_ces(key, series_id=CES_ELDERLY_SERIES),
        "oews": lambda: fetch_oews(key),
        "roles": lambda: fetch_roles(key),
        "census": fetch_census,
        "nhe_t14": fetch_nhe_t14,
        "hc_qcew": fetch_hc_qcew,
        "workforce_occ": lambda: fetch_workforce_occ(key),
        **industry_fetchers(key),
    }, skip=skip, health_path=HEALTH_PATH, runlog_path=RUNLOG_PATH)
    # Fail the job only if every source failed, so the site still deploys otherwise.
    return 0 if any(s["ok"] for s in status.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
