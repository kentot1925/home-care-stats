"""Tests for the HVAC and real estate fetchers and pages, with responses shaped like the BLS API."""

import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_industry as bi  # noqa: E402
import fetch_data as fd  # noqa: E402

TODAY = datetime(2026, 12, 15, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parent.parent


def ok(series):
    return {"status": "REQUEST_SUCCEEDED", "message": [], "Results": {"series": series}}


def ces_post(url, payload):
    series = []
    for n, sid in enumerate(payload["seriesid"]):
        data = []
        for y in range(int(payload["startyear"]), int(payload["endyear"]) + 1):
            for m in range(1, 13):
                if (y, m) > (2026, 11):
                    continue
                pt = {"year": str(y), "period": f"M{m:02d}", "value": f"{1300 - n * 150 + (y - 2020) * 5 + m * 0.5:.1f}", "footnotes": [{}]}
                if (y, m) >= (2026, 10):
                    pt["footnotes"] = [{"code": "P", "text": "preliminary"}]
                data.append(pt)
        series.append({"seriesID": sid, "data": data})
    return ok(series)


def oews_post(url, payload):
    vals = {"01": "25000", "08": "22.50", "04": "48000", "13": "52000", "11": "38000", "15": "80000", "17": "1.10"}
    return ok([{"seriesID": sid, "data": [{"year": "2025", "period": "A01", "value": vals[sid[-2:]], "footnotes": [{}]}]}
               for sid in payload["seriesid"]])


QCEW_CSV = (
    '"area_fips","own_code","industry_code","agglvl_code","size_code","year","qtr","disclosure_code","annual_avg_estabs","annual_avg_emplvl","total_annual_wages","avg_annual_pay","lq_annual_avg_emplvl","oty_annual_avg_estabs_chg","oty_annual_avg_estabs_pct_chg","oty_annual_avg_emplvl_chg","oty_annual_avg_emplvl_pct_chg","oty_total_annual_wages_pct_chg","oty_avg_annual_pay_pct_chg"\n'
    '"US000","5","23822","17","0","2025","A","",123866,1315566,108077910880,82153,1.00,1540,1.3,28510,2.2,7.3,4.9\n'
    '"US000","3","23822","17","0","2025","A","",16,244,17415546,71497,1.00,-1,-5.9,-4,-1.6,2.1,4.0\n'
    + "".join(f'"{f}000","5","23822","57","0","2025","A","",{1000 + i},{10000 + i * 100},500000000,60000,1.0,5,0.5,50,0.5,3.0,2.0\n' for i, (f, _, _) in enumerate(fd.STATES))
    + '"02000","5","23822","57","0","2025","A","N",0,0,0,0,0,0,0,0,0,0,0\n'
)


def ppi_post(url, payload):
    series = []
    for sid in payload["seriesid"]:
        data = [{"year": str(y), "period": f"M{m:02d}", "value": f"{150 + (y - 2022) * 3 + m * 0.1:.3f}", "footnotes": [{}]}
                for y in range(int(payload["startyear"]), int(payload["endyear"]) + 1) for m in range(1, 13) if (y, m) <= (2026, 11)]
        series.append({"seriesID": sid, "data": data})
    return ok(series)


class FetchTests(unittest.TestCase):
    def test_qcew(self):
        d = fd.fetch_qcew("23822", "HVAC", get=lambda url: QCEW_CSV.encode(), today=TODAY)
        self.assertEqual(d["year"], 2025)
        self.assertEqual(d["us"]["establishments"], 123866)
        self.assertEqual(d["us"]["employment_pct_chg"], 2.2)
        ak = [s for s in d["states"] if s["abbr"] == "AK"][-1]
        self.assertIsNone(ak["employment"])  # not disclosed: never filled in

    def test_ppi(self):
        d = fd.fetch_ppi(fd.INDUSTRIES["re"]["ppi"], None, post=ppi_post, today=TODAY)
        self.assertEqual(len(d["series"]), 3)
        self.assertEqual(d["observations"][-1]["month"], "2026-11")

    def test_ces_group(self):
        cfg = fd.INDUSTRIES["re"]["ces"]
        d = fd.fetch_ces_group(cfg, None, post=ces_post, today=TODAY)
        self.assertEqual(d["main"], "CES5553100001")
        self.assertEqual(len(d["series"]), 6)
        self.assertEqual(d["observations"][-1]["month"], "2026-11")
        self.assertTrue(d["observations"][-1]["preliminary"])

    def test_ces_group_optional_series_missing(self):
        def post(url, payload):
            r = ces_post(url, payload)
            r["Results"]["series"] = r["Results"]["series"][:1]
            return r
        d = fd.fetch_ces_group(fd.INDUSTRIES["hvac"]["ces"], None, post=post, today=TODAY)
        self.assertEqual(list(d["series"]), ["CES2023822001"])

    def test_ces_group_main_missing_fails(self):
        def post(url, payload):
            return ok([])
        with self.assertRaises(fd.SourceError):
            fd.fetch_ces_group(fd.INDUSTRIES["hvac"]["ces"], None, post=post, today=TODAY)

    def test_roles(self):
        c = fd.INDUSTRIES["hvac"]
        d = fd.fetch_industry_roles(c["naics"], c["roles"], c["naics_title"], None, post=oews_post, today=TODAY)
        self.assertEqual(d["year"], 2025)
        self.assertEqual(d["roles"][0]["soc"], "43-9061")
        self.assertEqual(d["roles"][0]["hourly_median"], 22.5)

    def test_states(self):
        d = fd.fetch_occ_states("499021", "HVAC", None, post=oews_post, today=TODAY)
        self.assertEqual(len(d["states"]), 51)
        self.assertEqual(d["national"]["annual_median"], 52000)

    def test_weekly_skip(self):
        live = {"oews": {"year": 2025}, "hvac_roles": {"year": 2025}}
        self.assertNotIn("re_roles", fd.weekly_skip(True, 2, live))
        self.assertNotIn("hvac_states", fd.weekly_skip(False, 4, {"hvac_states": {"year": 2025}}))  # old schema: refetch
        self.assertIn("hvac_states", fd.weekly_skip(False, 4, {"hvac_states": {"year": 2025, "schema": 2}}))
        self.assertIn("oews", fd.weekly_skip(True, 2, live))
        self.assertEqual(fd.weekly_skip(False, 4, live), {"oews", "hvac_roles"})

    def test_series_ids_have_25_chars(self):
        self.assertEqual(len(fd.oews_series_id("S", "0600000", "01", "419022")), 25)


class PageTests(unittest.TestCase):
    def live(self):
        live = {}
        for ind, c in fd.INDUSTRIES.items():
            live[f"{ind}_jobs"] = fd.fetch_ces_group(c["ces"], None, post=ces_post, today=TODAY)
            live[f"{ind}_roles"] = fd.fetch_industry_roles(c["naics"], c["roles"], c["naics_title"], None, post=oews_post, today=TODAY)
            live[f"{ind}_states"] = fd.fetch_occ_states(c["state_occ"][0], c["state_occ"][1], None, post=oews_post, today=TODAY)
            live[f"{ind}_qcew"] = fd.fetch_qcew(c["qcew"][0], c["qcew"][1], get=lambda url: QCEW_CSV.encode(), today=TODAY)
            live[f"{ind}_ppi"] = fd.fetch_ppi(c["ppi"], None, post=ppi_post, today=TODAY)
        return live

    def test_pages_build_and_show_only_remote_roles(self):
        yearly = json.loads((ROOT / "config" / "yearly_data.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            paths = bi.build_all(Path(tmp), self.live(), yearly, {}, [], "2026-12-17T00:00:00Z")
            hvac, re_ = (p.read_text() for p in paths)
        for h in (hvac, re_):
            self.assertNotIn("NaN", h)
            self.assertNotIn("None", h)
        # Customer service (0.61) and receptionists (0) are listed only as left out.
        self.assertIn("Left out because they can't be done fully remotely: Customer Service Representatives", hvac)
        roles_table = hvac.split('id="roles"')[1].split("Which roles are shown")[0]
        self.assertNotIn("Receptionists", roles_table)
        self.assertNotIn("Customer Service", roles_table)
        self.assertIn("Dispatchers, Except Police, Fire, and Ambulance", roles_table)
        # Context roles (agents, property managers) are not office roles.
        re_roles = re_.split('id="roles"')[1].split("Which roles are shown")[0]
        self.assertNotIn("Real Estate Sales Agents", re_roles)

    def test_pages_build_without_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = bi.build_all(Path(tmp), {}, {}, {}, [], "2026-12-17T00:00:00Z")
            for p in paths:
                self.assertIn("not available yet", p.read_text())


if __name__ == "__main__":
    unittest.main()


class SeparationTests(unittest.TestCase):
    def test_each_page_carries_only_its_own_data(self):
        import build_site
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "site"
            build_site.build(out)
            hc = (out / "index.html").read_text()
            for word in ("\"hvac_jobs\"", "\"re_jobs\"", "hvac_outlook", "re_outlook", "HVAC: ", "Real estate: "):
                self.assertNotIn(word, hc)
            self.assertNotIn("hvac", json.loads((out / "data" / "live_data.json").read_text()))
            for slug, own, other in (("hvac", "hvac_", "re_"), ("real-estate", "re_", "hvac_")):
                d = json.loads((out / slug / "data" / "data.json").read_text())
                keys = list(d["live"]) + list(d["yearly"])
                self.assertTrue(all(k.startswith(own) for k in keys), keys)
                page = (out / slug / "index.html").read_text()
                self.assertNotIn("Home health", page)
                self.assertNotIn(other + "jobs", page)
            self.assertNotIn("Specialty trade contractors", (out / "hvac" / "index.html").read_text())
            self.assertNotIn("for all jobs", (out / "hvac" / "index.html").read_text())
            self.assertNotIn("all jobs:", (out / "hvac" / "index.html").read_text())


class HomeCareOverviewTests(unittest.TestCase):
    FIX = Path(__file__).resolve().parent / "fixtures_t14.xlsx"

    def test_nhe_table14(self):
        d = fd.parse_nhe_t14(self.FIX.read_bytes())
        self.assertEqual(d["latest_year"], 2025)
        last = d["levels"][-1]
        self.assertEqual((last["total"], last["medicare"], last["medicaid"]), (183.3, 60.1, 39.1))
        self.assertEqual(d["distribution"][-1]["private_insurance"], 22.7)
        self.assertTrue(all(r["year"] >= 1980 for r in d["distribution"]))

    def test_nhe_table14_from_zip(self):
        import io, zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("Table 14 Home Health Care Expenditures.xlsx", self.FIX.read_bytes())
            z.writestr("Table 15 Other.xlsx", b"x")
        d = fd.fetch_nhe_t14(get=lambda url: b.getvalue())
        self.assertEqual(d["latest_year"], 2025)

    def test_hc_qcew(self):
        d = fd.fetch_hc_qcew(get=lambda url: QCEW_CSV.encode(), today=TODAY)
        self.assertEqual(set(d["industries"]), {"6216", "62412"})
        self.assertEqual(d["year"], 2025)
