"""Numbers for the report: time per job, where it goes, flaky retries and cost."""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Dict, List

from . import pricing
from .classify import SETUP, category


def _pct(xs: List[float], q: float) -> float:
    if not xs:
        return 0.0
    s = sorted(xs)
    i = min(len(s) - 1, max(0, int(round(q * (len(s) - 1)))))
    return s[i]


@dataclass
class JobStats:
    workflow: str
    job: str
    runner: str
    runs: int
    attempts: int
    median_s: float
    p90_s: float
    total_min: float
    setup_share: float  # share of the job's time spent on setup steps
    github_usd: float
    jog_usd: float


@dataclass
class Flake:
    workflow: str
    job: str
    run_id: int
    head_sha: str
    failed_attempts: int
    wasted_s: float


@dataclass
class Report:
    repo: str
    first_run: str
    last_run: str
    runs: int
    jobs: int
    total_min: float
    billed_min: float  # GitHub per-minute rounding
    setup_min: float
    github_usd: float
    jog_usd: float
    priced_jobs: int
    unpriced_jobs: int
    flaky_jobs: int
    retried_jobs: int
    wasted_min: float
    job_stats: List[JobStats] = field(default_factory=list)
    flakes: List[Flake] = field(default_factory=list)
    slow_steps: List[dict] = field(default_factory=list)
    categories: Dict[str, float] = field(default_factory=dict)  # minutes per step category

    def to_dict(self) -> dict:
        return asdict(self)


def build(db: sqlite3.Connection, rates: dict, repo: str = "") -> Report:
    where, args = ("WHERE repo = ?", (repo,)) if repo else ("", ())
    jobs = [dict(r) for r in db.execute(f"SELECT * FROM jobs {where} ORDER BY started_at", args)]
    steps_by_job: Dict[int, List[dict]] = defaultdict(list)
    for s in db.execute("SELECT * FROM steps"):
        steps_by_job[s["job_id"]].append(dict(s))
    runs = {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM runs {where}", args)}

    cats: Dict[str, float] = defaultdict(float)
    step_tot: Dict[tuple, List[float]] = defaultdict(list)
    groups: Dict[tuple, List[dict]] = defaultdict(list)
    github_usd = jog_usd = billed = setup_s = 0.0
    priced = unpriced = 0
    for j in jobs:
        labels = json.loads(j["labels"] or "[]")
        j["labels_list"] = labels
        j["setup_s"] = 0.0
        for s in steps_by_job.get(j["id"], []):
            cat = category(s["name"])
            cats[cat] += s["seconds"] / 60.0
            step_tot[(j["workflow"], s["name"], cat)].append(s["seconds"])
            if cat == SETUP:
                j["setup_s"] += s["seconds"]
        setup_s += j["setup_s"]
        k = pricing.kind(labels)
        n = pricing.cores(labels, rates)
        if k in ("github-linux", "jog"):
            j["github_usd"] = pricing.github_cost(j["seconds"], n, rates)
            j["jog_usd"] = pricing.jog_cost(j["seconds"], n, rates)
            github_usd += j["github_usd"]
            jog_usd += j["jog_usd"]
            billed += -(-j["seconds"] // 60)  # ceil
            priced += 1
        else:
            j["github_usd"] = j["jog_usd"] = 0.0
            unpriced += 1
        groups[(j["workflow"], j["name"], ",".join(labels))].append(j)

    stats = []
    for (wf, name, runner), js in groups.items():
        ok = [j["seconds"] for j in js if j["conclusion"] == "success"]
        tot = sum(j["seconds"] for j in js)
        stats.append(JobStats(
            workflow=wf, job=name, runner=runner or "?", runs=len({j["run_id"] for j in js}), attempts=len(js),
            median_s=_pct(ok, 0.5), p90_s=_pct(ok, 0.9), total_min=tot / 60.0,
            setup_share=(sum(j["setup_s"] for j in js) / tot) if tot else 0.0,
            github_usd=sum(j["github_usd"] for j in js), jog_usd=sum(j["jog_usd"] for j in js),
        ))
    stats.sort(key=lambda s: -s.total_min)

    # A flaky job failed on one attempt and passed on a later attempt of the same run,
    # so the same commit both failed and passed.
    by_run_job: Dict[tuple, List[dict]] = defaultdict(list)
    for j in jobs:
        by_run_job[(j["run_id"], j["workflow"], j["name"])].append(j)
    flakes, retried = [], 0
    for (run_id, wf, name), js in by_run_job.items():
        js.sort(key=lambda j: j["run_attempt"])
        if len(js) > 1:
            retried += 1
        first_ok = next((i for i, j in enumerate(js) if j["conclusion"] == "success"), None)
        failed_before = [j for j in js[: first_ok or 0] if j["conclusion"] in ("failure", "timed_out")]
        if first_ok and failed_before:
            flakes.append(Flake(wf, name, run_id, (js[0]["head_sha"] or "")[:7], len(failed_before),
                                sum(j["seconds"] for j in failed_before)))
    flakes.sort(key=lambda f: -f.wasted_s)

    slow = [
        {"workflow": wf, "step": step, "category": cat, "count": len(xs), "total_min": sum(xs) / 60.0,
         "median_s": _pct(xs, 0.5)}
        for (wf, step, cat), xs in step_tot.items() if cat != "overhead"
    ]
    slow.sort(key=lambda r: -r["total_min"])

    times = [r["created_at"] for r in runs.values() if r["created_at"]]
    return Report(
        repo=repo or ", ".join(sorted({r["repo"] for r in runs.values()})),
        first_run=min(times) if times else "", last_run=max(times) if times else "",
        runs=len(runs), jobs=len(jobs), total_min=sum(j["seconds"] for j in jobs) / 60.0, billed_min=billed,
        setup_min=setup_s / 60.0, github_usd=github_usd, jog_usd=jog_usd, priced_jobs=priced,
        unpriced_jobs=unpriced, flaky_jobs=len(flakes), retried_jobs=retried,
        wasted_min=sum(f.wasted_s for f in flakes) / 60.0, job_stats=stats, flakes=flakes, slow_steps=slow[:15],
        categories=dict(sorted(cats.items(), key=lambda kv: -kv[1])),
    )


def export_history(db: sqlite3.Connection, path: str) -> int:
    """Job durations as CSV in bench-sentinel's format, to watch them over time."""
    import csv

    n = 0
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["series", "value", "order", "label", "direction", "fp.runner"])
        for j in db.execute("SELECT * FROM jobs WHERE conclusion = 'success' ORDER BY started_at"):
            runner = ",".join(json.loads(j["labels"] or "[]"))
            w.writerow([f"{j['workflow']} / {j['name']}", f"{j['seconds']:.0f}", j["started_at"],
                        (j["head_sha"] or "")[:7], "lower", runner])
            n += 1
    return n
