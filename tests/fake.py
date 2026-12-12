"""Builders for GitHub API shaped runs and jobs."""


def ts(minute, second=0, day=1):
    return f"2026-12-{day:02d}T10:{minute:02d}:{second:02d}Z"


def step(n, name, start, end):
    return {"number": n, "name": name, "conclusion": "success", "started_at": start, "completed_at": end}


def job(job_id, run_id, name="test", attempt=1, conclusion="success", start=0, minutes=5, labels=None,
        sha="abc1234def", day=1, workflow="CI"):
    s, e = ts(start, day=day), ts(start + minutes, day=day)
    return {
        "id": job_id, "run_id": run_id, "run_attempt": attempt, "name": name, "workflow_name": workflow,
        "head_sha": sha, "labels": labels or ["ubuntu-latest"], "conclusion": conclusion,
        "started_at": s, "completed_at": e,
        "steps": [
            step(1, "Set up job", s, ts(start, 5, day)),
            step(2, "Run actions/checkout@v4", ts(start, 5, day), ts(start, 15, day)),
            step(3, "Install dependencies", ts(start, 15, day), ts(start + 2, 15, day)),
            step(4, "Run npm test", ts(start + 2, 15, day), e),
        ],
    }


def run(run_id, attempt=1, sha="abc1234def", day=1, name="CI"):
    return {"id": run_id, "name": name, "event": "push", "head_branch": "main", "head_sha": sha,
            "run_attempt": attempt, "conclusion": "success", "created_at": ts(0, day=day),
            "updated_at": ts(30, day=day)}
