"""SQLite store, so fetching is incremental and reports are offline."""
from __future__ import annotations

import json
import sqlite3
from typing import Iterable

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY, repo TEXT, workflow TEXT, event TEXT, branch TEXT, head_sha TEXT,
  run_attempt INTEGER, conclusion TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY, run_id INTEGER, run_attempt INTEGER, repo TEXT, workflow TEXT, name TEXT,
  head_sha TEXT, labels TEXT, conclusion TEXT, started_at TEXT, completed_at TEXT, seconds REAL
);
CREATE TABLE IF NOT EXISTS steps (
  job_id INTEGER, number INTEGER, name TEXT, conclusion TEXT, seconds REAL,
  PRIMARY KEY (job_id, number)
);
CREATE INDEX IF NOT EXISTS jobs_run ON jobs(run_id);
"""


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def seconds_between(start, end) -> float:
    from datetime import datetime

    if not start or not end:
        return 0.0
    a = datetime.fromisoformat(start.replace("Z", "+00:00"))
    b = datetime.fromisoformat(end.replace("Z", "+00:00"))
    return max(0.0, (b - a).total_seconds())


def known_run(db: sqlite3.Connection, run: dict) -> bool:
    row = db.execute("SELECT run_attempt FROM runs WHERE id = ?", (run["id"],)).fetchone()
    return row is not None and row["run_attempt"] >= int(run.get("run_attempt") or 1)


def save_run(db: sqlite3.Connection, repo: str, run: dict, jobs: Iterable[dict]) -> int:
    db.execute(
        "INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?)",
        (run["id"], repo, run.get("name") or "", run.get("event") or "", run.get("head_branch") or "",
         run.get("head_sha") or "", int(run.get("run_attempt") or 1), run.get("conclusion") or "",
         run.get("created_at") or "", run.get("updated_at") or ""),
    )
    n = 0
    for job in jobs:
        n += 1
        db.execute(
            "INSERT OR REPLACE INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (job["id"], run["id"], int(job.get("run_attempt") or 1), repo,
             job.get("workflow_name") or run.get("name") or "", job.get("name") or "",
             job.get("head_sha") or run.get("head_sha") or "", json.dumps(sorted(job.get("labels") or [])),
             job.get("conclusion") or "", job.get("started_at") or "", job.get("completed_at") or "",
             seconds_between(job.get("started_at"), job.get("completed_at"))),
        )
        for step in job.get("steps") or []:
            db.execute(
                "INSERT OR REPLACE INTO steps VALUES (?,?,?,?,?)",
                (job["id"], int(step.get("number") or 0), step.get("name") or "", step.get("conclusion") or "",
                 seconds_between(step.get("started_at"), step.get("completed_at"))),
            )
    db.commit()
    return n
