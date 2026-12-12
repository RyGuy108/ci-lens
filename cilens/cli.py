"""ci-lens fetch | report | stale | export"""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date, timedelta
from typing import List, Optional

from . import __version__, analysis, github, pricing, report, stale, store


def cmd_fetch(a) -> int:
    fetch = github.http_fetch(github.token_from_env())
    since = (date.today() - timedelta(days=a.days)).isoformat()
    db = store.connect(a.db)
    new = jobs = 0
    for run in github.runs(fetch, a.repo, since, a.branch):
        if store.known_run(db, run):
            continue
        jobs += store.save_run(db, a.repo, run, github.jobs(fetch, a.repo, run["id"]))
        new += 1
        if new % 25 == 0:
            print(f"  {new} runs...", file=sys.stderr)
    print(f"Saved {new} new runs ({jobs} jobs) from {a.repo} since {since} to {a.db}.")
    return 0


def cmd_report(a) -> int:
    db = store.connect(a.db)
    r = analysis.build(db, pricing.load_rates(a.rates), a.repo or "")
    if not r.jobs:
        print("No jobs in the database yet. Run `ci-lens fetch OWNER/REPO` first.", file=sys.stderr)
        return 2
    md = report.markdown(r, a.top)
    print(md)
    if a.html:
        with open(a.html, "w", encoding="utf-8") as f:
            f.write(report.to_html(r))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            f.write(report.to_json(r))
    if a.github_summary and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(md + "\n")
    return 0


def cmd_stale(a) -> int:
    res = stale.check(a.repo_dir, a.since_commit, a.since_time, a.input)
    print(res.text())
    if res.stale and a.db and os.path.exists(a.db):
        r = analysis.build(store.connect(a.db), pricing.load_rates(None))
        if r.jobs:
            per_job = r.setup_min / max(1, r.jobs)
            print(f"In CI, setup steps take about {per_job:.1f} min per job; "
                  "machines started from this snapshot redo that work until it is rebuilt.")
    return 1 if (res.stale and a.fail_if_stale) else 0


def cmd_export(a) -> int:
    n = analysis.export_history(store.connect(a.db), a.csv)
    print(f"Wrote {n} job durations to {a.csv} (bench-sentinel csv format).")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="ci-lens", description="Where your GitHub Actions time and money go.")
    ap.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="save workflow runs and jobs from the GitHub API")
    f.add_argument("repo", help="OWNER/REPO")
    f.add_argument("--days", type=int, default=14)
    f.add_argument("--branch")
    f.add_argument("--db", default="ci-lens.db")
    f.set_defaults(func=cmd_fetch)

    r = sub.add_parser("report", help="summarise time, setup share, flaky retries and cost")
    r.add_argument("--db", default="ci-lens.db")
    r.add_argument("--repo", help="only this OWNER/REPO, if the database holds several")
    r.add_argument("--rates", help="JSON file overriding the default prices")
    r.add_argument("--top", type=int, default=10)
    r.add_argument("--html")
    r.add_argument("--json")
    r.add_argument("--github-summary", action="store_true")
    r.set_defaults(func=cmd_report)

    s = sub.add_parser("stale", help="check whether a snapshot is older than its lockfiles")
    s.add_argument("--repo-dir", default=".")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--since-commit", help="commit the snapshot was built from")
    g.add_argument("--since-time", help="when the snapshot was built (ISO 8601)")
    s.add_argument("--input", action="append", default=[], help="extra setup file or glob (repeatable)")
    s.add_argument("--db", help="ci-lens database, to estimate the setup time at stake")
    s.add_argument("--fail-if-stale", action="store_true", help="exit 1 when stale, e.g. to trigger a rebuild")
    s.set_defaults(func=cmd_stale)

    e = sub.add_parser("export", help="write job durations as CSV for bench-sentinel")
    e.add_argument("--db", default="ci-lens.db")
    e.add_argument("--csv", default="ci-history.csv")
    e.set_defaults(func=cmd_export)
    return ap


def main(argv: Optional[List[str]] = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        return a.func(a)
    except github.GitHubError as e:
        print(f"ci-lens: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
