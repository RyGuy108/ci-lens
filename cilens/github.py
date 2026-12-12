"""Minimal GitHub REST client for workflow runs and jobs (standard library only)."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable, Dict, Iterator, Optional

API = "https://api.github.com"
Fetch = Callable[[str], dict]


class GitHubError(RuntimeError):
    pass


def token_from_env() -> Optional[str]:
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")


def http_fetch(token: Optional[str] = None, max_wait: float = 120.0, sleep=time.sleep) -> Fetch:
    """A fetch function that waits out rate limits instead of failing half way."""

    def fetch(url: str) -> dict:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "ci-lens"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        for attempt in range(4):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                limited = e.code == 429 or (e.code == 403 and e.headers.get("X-RateLimit-Remaining") == "0")
                if not limited or attempt == 3:
                    body = e.read().decode(errors="replace")[:200]
                    raise GitHubError(f"GET {url} -> {e.code}: {body}") from None
                wait = float(e.headers.get("Retry-After") or 0)
                reset = e.headers.get("X-RateLimit-Reset")
                if not wait and reset:
                    wait = max(0.0, float(reset) - time.time())
                wait = wait or 30.0
                if wait > max_wait:
                    raise GitHubError(f"rate limited for {wait:.0f}s; set GITHUB_TOKEN or try later") from None
                sleep(wait)
        raise GitHubError(f"GET {url} failed")

    return fetch


def _paged(fetch: Fetch, url: str, key: str, max_pages: int = 50) -> Iterator[dict]:
    sep = "&" if "?" in url else "?"
    for page in range(1, max_pages + 1):
        data = fetch(f"{url}{sep}per_page=100&page={page}")
        items = data.get(key) or []
        yield from items
        if len(items) < 100:
            return


def runs(fetch: Fetch, repo: str, since: str, branch: Optional[str] = None) -> Iterator[dict]:
    """Completed workflow runs created on or after `since` (YYYY-MM-DD)."""
    q: Dict[str, str] = {"created": f">={since}", "status": "completed"}
    if branch:
        q["branch"] = branch
    url = f"{API}/repos/{repo}/actions/runs?{urllib.parse.urlencode(q)}"
    yield from _paged(fetch, url, "workflow_runs")


def jobs(fetch: Fetch, repo: str, run_id: int) -> Iterator[dict]:
    """Jobs of every attempt of a run, so retried failures are visible."""
    yield from _paged(fetch, f"{API}/repos/{repo}/actions/runs/{run_id}/jobs?filter=all", "jobs")
