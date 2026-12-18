"""Tests for check_reminders.py with a fake GitHub."""

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import check_reminders as cr  # noqa: E402

YEARLY = {
    "nhe": {"source": "CMS National Health Expenditure Accounts", "url": "https://www.cms.gov/x", "edition": "2024 data",
            "next_edition": "2025 data", "next_due": "2027-01-15"},
    "medpac": {"source": "MedPAC", "url": "https://www.medpac.gov/x", "edition": "March 2026 report",
               "next_edition": "March 2027 report", "next_due": "2027-03-20"},
    "industries": {"source": "BLS", "rows": []},
    "release_calendar": [],
}


class FakeGitHub:
    def __init__(self, open_issues=None):
        self.issues = list(open_issues or [])
        self.created, self.closed = [], []

    def open_issues(self):
        return self.issues

    def create(self, title, body):
        self.created.append((title, body))

    def close(self, number, note):
        self.closed.append(number)


class TestReminders(unittest.TestCase):
    def test_nothing_due_before_dates(self):
        gh = FakeGitHub()
        cr.sync(gh, YEARLY, date(2026, 12, 17))
        self.assertEqual(gh.created, [])

    def test_opens_issue_once_when_due(self):
        gh = FakeGitHub()
        cr.sync(gh, YEARLY, date(2027, 1, 20))
        self.assertEqual(len(gh.created), 1)
        title, body = gh.created[0]
        self.assertEqual(title, "Yearly update due: CMS National Health Expenditure Accounts (2025 data)")
        self.assertIn('"nhe"', body)
        gh2 = FakeGitHub([{"number": 4, "title": title}])
        cr.sync(gh2, YEARLY, date(2027, 1, 21))
        self.assertEqual(gh2.created, [])  # already open, not duplicated

    def test_closes_issue_after_due_date_moves(self):
        updated = dict(YEARLY, nhe=dict(YEARLY["nhe"], next_due="2028-01-15", next_edition="2026 data"))
        gh = FakeGitHub([{"number": 4, "title": "Yearly update due: CMS National Health Expenditure Accounts (2025 data)"}])
        cr.sync(gh, updated, date(2027, 1, 25))
        self.assertEqual(gh.closed, [4])

    def test_dry_run_without_github(self):
        actions = cr.sync(None, YEARLY, date(2027, 4, 1))
        self.assertEqual(len([a for a in actions if a.startswith("opened")]), 2)


if __name__ == "__main__":
    unittest.main()


class TestHealthAndAlerts(unittest.TestCase):
    def test_record_health_and_alert_threshold(self):
        import tempfile, json as _j, sys as _s
        from pathlib import Path as _P
        _s.path.insert(0, str(_P(__file__).resolve().parent.parent / "scripts"))
        import fetch_data, notify_failures
        with tempfile.TemporaryDirectory() as d:
            hp, rp = _P(d) / "h.json", _P(d) / "r.json"
            bad = {"ces": {"ok": False, "checked_at": "2026-12-01T00:00:00Z", "changed": False, "message": "Kept previous data: timeout"},
                   "oews": {"ok": True, "checked_at": None, "changed": False, "skipped": True, "message": "weekly"}}
            fetch_data.record_health(bad, "2026-12-01T00:00:00Z", hp, rp)
            h = _j.loads(hp.read_text())
            self.assertEqual(h["ces"]["fail_streak"], 1)
            self.assertEqual(notify_failures.plan(h, {})[0], [])          # one failure: no alert
            fetch_data.record_health(bad, "2026-12-02T00:00:00Z", hp, rp)
            h = _j.loads(hp.read_text())
            opened, _ = notify_failures.plan(h, {})
            self.assertEqual(len(opened), 1)                                # two in a row: alert
            title = opened[0][0]
            good = {"ces": {"ok": True, "checked_at": "2026-12-03T00:00:00Z", "changed": True, "message": "Updated"}}
            fetch_data.record_health(good, "2026-12-03T00:00:00Z", hp, rp)
            h = _j.loads(hp.read_text())
            self.assertEqual(h["ces"]["fail_streak"], 0)
            self.assertEqual(h["ces"]["last_changed"], "2026-12-03T00:00:00Z")
            self.assertEqual(notify_failures.plan(h, {title: 7})[1][0][0], 7)  # recovered: close
            log = _j.loads(rp.read_text())
            self.assertEqual(len(log), 3)
            self.assertEqual(log[0]["changed"], ["ces"])
            self.assertIn("ces", log[1]["failed"])
