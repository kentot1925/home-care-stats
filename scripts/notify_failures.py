#!/usr/bin/env python3
"""Open a GitHub issue when an automatic data source keeps failing, and close it when it recovers.

Reads data/source_health.json (written by fetch_data.py).
  * A source that has failed on 2 or more checks in a row gets an issue
    "Data refresh failing: <source>". GitHub emails the repository owner.
    One failure is not reported: BLS and CMS sites have short outages.
  * When the source succeeds again, the open issue is closed with a note.
The page always keeps showing the last good data for a failing source.

Needs GITHUB_TOKEN and GITHUB_REPOSITORY (set inside GitHub Actions); without them it is a dry run.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_reminders import GitHub  # noqa: E402
from fetch_data import LABELS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "Data refresh failing: "
LABEL = "data-refresh"
THRESHOLD = 2


def plan(health: dict, open_titles: dict) -> tuple[list[tuple[str, str]], list[tuple[int, str]]]:
    """Return (issues to open: [(title, body)], issues to close: [(number, note)])."""
    to_open, to_close = [], []
    for key, h in sorted(health.items()):
        name = LABELS.get(key, key)
        title = PREFIX + name
        failing = int(h.get("fail_streak") or 0) >= THRESHOLD
        if failing and title not in open_titles:
            body = "\n".join([
                f"The automatic update for **{name}** (`{key}`) has failed {h['fail_streak']} times in a row.",
                f"Last error ({h.get('last_failed')}): {h.get('last_error')}",
                f"Last successful check: {h.get('last_ok') or 'never'}",
                "",
                "The page keeps showing the last good data for this source and labels it on the Updates section.",
                "Nothing is estimated or filled in.",
                "",
                "This issue closes itself when the source works again. If it keeps failing, ask Claude:",
                "\"Check why the home care stats data refresh is failing.\"",
            ])
            to_open.append((title, body))
        if not failing and title in open_titles and h.get("last_ok"):
            to_close.append((open_titles[title], f"Recovered: checked successfully at {h['last_ok']}."))
    return to_open, to_close


def main() -> int:
    path = ROOT / "data" / "source_health.json"
    health = json.loads(path.read_text()) if path.exists() else {}
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    gh = GitHub(repo, token) if token and repo else None
    open_titles = {}
    if gh:
        for i in gh.call("GET", "/issues?state=open&per_page=100") or []:
            if "pull_request" not in i and i["title"].startswith(PREFIX):
                open_titles[i["title"]] = i["number"]
    to_open, to_close = plan(health, open_titles)
    for title, body in to_open:
        print("open:", title)
        if gh:
            gh.call("POST", "/issues", {"title": title, "body": body, "labels": [LABEL]})
    for number, note in to_close:
        print("close: #", number)
        if gh:
            gh.close(number, note)
    if not to_open and not to_close:
        print("no data-refresh issues to open or close")
    return 0


if __name__ == "__main__":
    sys.exit(main())
