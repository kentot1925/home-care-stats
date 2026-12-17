"""Tests for fetch_data.py using responses shaped like the real BLS and Census output."""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import fetch_data as fd  # noqa: E402

TODAY = datetime(2026, 12, 15, tzinfo=timezone.utc)


def bls_ok(series):
    return {"status": "REQUEST_SUCCEEDED", "responseTime": 50, "message": [], "Results": {"series": series}}


def fake_ces_post(url, payload):
    sid = payload["seriesid"][0]
    data = []
    for year in range(int(payload["startyear"]), int(payload["endyear"]) + 1):
        for m in range(1, 13):
            if (year, m) > (2026, 11):
                continue
            pt = {"year": str(year), "period": f"M{m:02d}", "periodName": "x", "value": f"{1500 + (year - 2020) * 60 + m:.1f}", "footnotes": [{}]}
            if (year, m) >= (2026, 10):
                pt["footnotes"] = [{"code": "P", "text": "preliminary"}]
            data.append(pt)
    return bls_ok([{"seriesID": sid, "data": data}])


def fake_oews_post(url, payload):
    series = []
    for sid in payload["seriesid"]:
        dt = sid[-2:]
        value = {"01": "50000", "03": "18.00", "04": "37000", "08": "17.50", "11": "28000", "13": "36400", "15": "46000", "17": "1.05"}[dt]
        if sid.startswith("OEUN") and dt == "01":
            value = "4400000"
        if sid == fd.oews_series_id("S", "5600000", "04"):
            value = "-"  # suppressed by BLS
        series.append({"seriesID": sid, "data": [{"year": "2025", "period": "A01", "periodName": "Annual", "value": value, "footnotes": [{}]}]})
    return bls_ok(series)


CENSUS_CSV = "SEX,AGE,ESTIMATESBASE2020,POPESTIMATE2020,POPESTIMATE2025\n" + "\n".join(
    [f"0,{a},1,1,{4_300_000 if a < 65 else 1_800_000}" for a in range(0, 86)]
    + ["0,999,1,1,{}".format(65 * 4_300_000 + 21 * 1_800_000)]
    + [f"1,{a},1,1,999" for a in range(0, 86)]
) + "\n"


class TestFetch(unittest.TestCase):
    def test_ces_parses_months_and_preliminary_flags(self):
        out = fd.fetch_ces(None, post=fake_ces_post, today=TODAY)
        obs = out["observations"]
        self.assertEqual(obs[0]["month"], "2020-01")
        self.assertEqual(obs[-1]["month"], "2026-11")
        self.assertTrue(obs[-1]["preliminary"])
        self.assertFalse(obs[-3]["preliminary"])
        self.assertEqual(obs[-1]["jobs_thousands"], 1500 + 6 * 60 + 11)

    def test_ces_splits_into_ten_year_windows_without_key(self):
        calls = []
        def post(url, payload):
            calls.append(payload)
            return fake_ces_post(url, payload)
        fd.fetch_ces(None, post=post, today=datetime(2031, 1, 5, tzinfo=timezone.utc))
        self.assertEqual([(c["startyear"], c["endyear"]) for c in calls], [("2020", "2029"), ("2030", "2031")])

    def test_ces_rejects_implausible_values(self):
        def post(url, payload):
            r = fake_ces_post(url, payload)
            r["Results"]["series"][0]["data"][0]["value"] = "99999"
            return r
        with self.assertRaises(fd.SourceError):
            fd.fetch_ces(None, post=post, today=TODAY)

    def test_bls_error_status_raises(self):
        def post(url, payload):
            return {"status": "REQUEST_NOT_PROCESSED", "message": ["Daily threshold exceeded"]}
        with self.assertRaises(fd.SourceError) as ctx:
            fd.fetch_ces(None, post=post, today=TODAY)
        self.assertIn("Daily threshold", str(ctx.exception))

    def test_oews_series_ids_and_parsing(self):
        self.assertEqual(fd.oews_series_id("N", "0000000", "13"), "OEUN000000000000031112013")
        self.assertEqual(fd.oews_series_id("S", "0600000", "01"), "OEUS060000000000031112001")
        calls = []
        def post(url, payload):
            calls.append(len(payload["seriesid"]))
            return fake_oews_post(url, payload)
        out = fd.fetch_oews(None, post=post, today=TODAY)
        self.assertTrue(all(n <= 25 for n in calls))
        self.assertEqual(out["year"], 2025)
        self.assertEqual(out["national"]["annual_median"], 36400)
        self.assertEqual(len(out["states"]), 51)
        wy = next(s for s in out["states"] if s["abbr"] == "WY")
        self.assertIsNone(wy["annual_mean"])  # suppressed value stays blank, not guessed

    def test_census_parses_and_sums_65_plus(self):
        def get(url):
            if "2025" in url:
                return CENSUS_CSV.encode()
            raise fd.SourceError("404")
        out = fd.fetch_census(get=get, today=TODAY)
        self.assertEqual(out["vintage"], 2025)
        self.assertEqual(out["population_65_plus"], 21 * 1_800_000)
        self.assertEqual(out["total_population"], 65 * 4_300_000 + 21 * 1_800_000)
        self.assertAlmostEqual(out["share_65_plus_pct"], round(21 * 1.8 / (279.5 + 37.8) * 100, 1))

    def test_run_keeps_previous_data_when_a_source_fails(self):
        with tempfile.TemporaryDirectory() as d:
            live, status = Path(d) / "live.json", Path(d) / "status.json"
            prev = {"ces": {"observations": [{"month": "2026-10", "jobs_thousands": 1903.6}]}}
            live.write_text(json.dumps(prev))
            def boom():
                raise fd.SourceError("site down")
            st = fd.run({"ces": boom}, live_path=live, status_path=status)
            self.assertFalse(st["ces"]["ok"])
            self.assertEqual(json.loads(live.read_text())["ces"], prev["ces"])

    def test_run_refuses_older_edition(self):
        with tempfile.TemporaryDirectory() as d:
            live, status = Path(d) / "live.json", Path(d) / "status.json"
            live.write_text(json.dumps({"oews": {"year": 2025, "national": {}}}))
            st = fd.run({"oews": lambda: {"year": 2024, "national": {}}}, live_path=live, status_path=status)
            self.assertFalse(st["oews"]["ok"])
            self.assertEqual(json.loads(live.read_text())["oews"]["year"], 2025)


def fake_roles_post(url, payload):
    series = []
    for sid in payload["seriesid"]:
        dt = sid[-2:]
        value = {"01": "12000", "08": "19.50", "13": "40560", "04": "41200"}[dt]
        if sid[17:23] == "431011" and dt == "08":
            value = "*"  # suppressed
        series.append({"seriesID": sid, "data": [{"year": "2025", "period": "A01", "value": value, "footnotes": [{}]}]})
    return bls_ok(series)


class TestNewSources(unittest.TestCase):
    def test_second_ces_series(self):
        out = fd.fetch_ces(None, post=fake_ces_post, today=TODAY, series_id=fd.CES_ELDERLY_SERIES)
        self.assertEqual(out["series_id"], "CES6562412001")
        self.assertIn("elderly", out["title"])

    def test_roles_series_ids_and_parsing(self):
        seen = []
        def post(url, payload):
            seen.extend(payload["seriesid"])
            return fake_roles_post(url, payload)
        out = fd.fetch_roles(None, post=post, today=TODAY)
        self.assertIn("OEUN000000062160043601308", seen)  # medical secretaries, hourly median
        self.assertEqual(len(out["roles"]), len(fd.ROLES))
        sup = next(r for r in out["roles"] if r["soc"] == "43-1011")
        self.assertIsNone(sup["hourly_median"])
        self.assertEqual(out["roles"][0]["annual_median"], 40560)

    def test_change_notes(self):
        old = {"observations": [{"month": "2026-09", "jobs_thousands": 1893.1}, {"month": "2026-10", "jobs_thousands": 1903.6}]}
        new = {"observations": [{"month": "2026-09", "jobs_thousands": 1892.1}, {"month": "2026-10", "jobs_thousands": 1903.2},
                                {"month": "2026-11", "jobs_thousands": 1906.8}]}
        notes = fd.describe_changes("ces", old, new)
        self.assertEqual(notes[0], "Home health care jobs: November 2026 added, 1,906,800 (+3,600 from the month before)")
        self.assertEqual(notes[1], "Home health care jobs: October 2026 revised from 1,903,600 to 1,903,200")

    def test_run_logs_changes_and_skips_weekly(self):
        with tempfile.TemporaryDirectory() as d:
            live, status, changes = Path(d) / "l.json", Path(d) / "s.json", Path(d) / "c.json"
            live.write_text(json.dumps({"census": {"vintage": 2025}}))
            st = fd.run({"ces": lambda: {"observations": [{"month": "2026-11", "jobs_thousands": 1906.8}]},
                         "census": lambda: 1 / 0}, live_path=live, status_path=status, changes_path=changes, skip={"census"})
            self.assertTrue(st["census"]["skipped"])
            self.assertEqual(json.loads(changes.read_text())[0]["notes"], ["Home health care jobs: series added; November 2026 stands at 1,906,800"])
            st = fd.run({"ces": lambda: {"observations": [{"month": "2026-11", "jobs_thousands": 1906.8}]}},
                        live_path=live, status_path=status, changes_path=changes)
            self.assertEqual(len(json.loads(changes.read_text())), 1)  # no change, no new entry
            st = fd.run({"ces": lambda: {"observations": [{"month": "2026-12", "jobs_thousands": 1910.0}]}},
                        live_path=live, status_path=status, changes_path=changes)
            log = json.loads(changes.read_text())
            self.assertEqual(len(log), 1)  # same day: merged into one entry
            self.assertEqual(len(log[0]["notes"]), 2)


if __name__ == "__main__":
    unittest.main()
