#!/usr/bin/env python3
"""Open a GitHub issue when a yearly figure is due for its new edition.

Reads next_due and next_edition from each section of config/yearly_data.json.
  * When next_due has passed, an issue "Yearly update due: <source>" is opened
    (once; an open one is left alone). GitHub emails the repository owner.
  * When next_due is moved forward after the update, the open issue for that
    source is closed with a note.

Needs GITHUB_TOKEN and GITHUB_REPOSITORY (both set inside GitHub Actions).
Without them it only prints what it would do.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TITLE_PREFIX = "Yearly update due: "
LABEL = "yearly-update"


def due_sections(yearly: dict, today: date) -> tuple[list[dict], list[dict]]:
    """Split sections with a next_due date into (due now, not yet due)."""
    due, not_due = [], []
    for key, sec in yearly.items():
        if not isinstance(sec, dict) or not sec.get("next_due"):
            continue
        item = {"key": key, "source": sec.get("source", key), "url": sec.get("url", ""),
                "edition": sec.get("edition", ""), "next_edition": sec.get("next_edition", "the next edition"),
                "next_due": sec["next_due"]}
        (due if date.fromisoformat(sec["next_due"]) <= today else not_due).append(item)
    return due, not_due


def issue_body(item: dict) -> str:
    return "\n".join([
        f"**{item['source']}** should have published its **{item['next_edition']}** by {item['next_due']}.",
        f"The page still shows: {item['edition']}.",
        "",
        f"Source: {item['url']}",
        "",
        "**To update** (copy numbers exactly; never estimate):",
        "1. Open `config/yearly_data.json` and choose the pencil icon.",
        f"2. In the `\"{item['key']}\"` section, replace the numbers, `edition` and `verified_on`.",
        "3. Set `next_edition` and `next_due` to the following year's edition.",
        "4. Commit. The page rebuilds in about two minutes and this issue closes itself.",
        "",
        "Or ask Claude: \"Update the yearly figures on the home care stats page.\"",
        "",
        "If the source hasn't published yet, move `next_due` a few weeks later and commit.",
    ])


class GitHub:
    def __init__(self, repo: str, token: str):
        self.base = f"https://api.github.com/repos/{repo}"
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            self.base + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                     "Content-Type": "application/json", "User-Agent": "home-care-stats"})
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return json.loads(raw) if raw else None

    def open_issues(self) -> list[dict]:
        issues = self.call("GET", "/issues?state=open&per_page=100") or []
        return [i for i in issues if "pull_request" not in i and i["title"].startswith(TITLE_PREFIX)]

    def create(self, title: str, body: str):
        return self.call("POST", "/issues", {"title": title, "body": body, "labels": [LABEL]})

    def close(self, number: int, note: str):
        self.call("POST", f"/issues/{number}/comments", {"body": note})
        self.call("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": "completed"})


def sync(gh, yearly: dict, today: date) -> list[str]:
    due, not_due = due_sections(yearly, today)
    actions = []
    open_by_source = {}
    for i in (gh.open_issues() if gh else []):
        open_by_source[i["title"][len(TITLE_PREFIX):].split(" (")[0]] = i
    for item in due:
        if item["source"] in open_by_source:
            actions.append(f"still due: {item['source']} (issue #{open_by_source[item['source']]['number']} open)")
            continue
        title = f"{TITLE_PREFIX}{item['source']} ({item['next_edition']})"
        if gh:
            gh.create(title, issue_body(item))
        actions.append(f"opened: {title}")
    for item in not_due:
        issue = open_by_source.get(item["source"])
        if issue:
            if gh:
                gh.close(issue["number"], f"Updated. Next edition ({item['next_edition']}) is due by {item['next_due']}.")
            actions.append(f"closed: #{issue['number']} {item['source']}")
    return actions


def main() -> int:
    yearly = json.loads((ROOT / "config" / "yearly_data.json").read_text())
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    gh = GitHub(repo, token) if token and repo else None
    if not gh:
        print("No GITHUB_TOKEN/GITHUB_REPOSITORY: dry run")
    today = datetime.now(timezone.utc).date()
    for line in sync(gh, yearly, today) or ["nothing due"]:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
