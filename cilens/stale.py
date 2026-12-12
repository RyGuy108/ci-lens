"""Is a pre-built environment (devbox snapshot, cache, image) older than its inputs?

A snapshot taken after `npm ci` is only fast while package-lock.json matches.
Once a dependency changes, every machine started from the old snapshot redoes
the install, quietly. This compares the snapshot with the newest change to the
files it was built from.
"""
from __future__ import annotations

import fnmatch
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional

LOCKFILES = [
    "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock",
    "uv.lock", "poetry.lock", "Pipfile.lock", "requirements*.txt", "Cargo.lock", "go.sum", "Gemfile.lock",
    "composer.lock", "mix.lock", "pubspec.lock", "flake.lock", ".tool-versions", ".nvmrc", ".python-version",
    "Dockerfile", "devcontainer.json",
]


@dataclass
class Change:
    path: str
    commit: str
    when: str
    subject: str


@dataclass
class StaleResult:
    stale: bool
    inputs: List[str]
    changes: List[Change] = field(default_factory=list)
    reference: str = ""

    def text(self) -> str:
        if not self.inputs:
            return "No lockfiles or setup files found, so there is nothing to compare."
        if not self.stale:
            return f"Up to date: none of {len(self.inputs)} setup inputs changed since {self.reference}."
        lines = [f"Stale: {len({c.path for c in self.changes})} setup input(s) changed since {self.reference}."]
        for c in self.changes:
            lines.append(f"  {c.path}: {c.commit} {c.when} {c.subject}")
        return "\n".join(lines)


def _git(repo: str, *args: str) -> str:
    return subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True).stdout


def find_inputs(repo: str, extra: Optional[List[str]] = None) -> List[str]:
    tracked = _git(repo, "ls-files").splitlines()
    pats = LOCKFILES + list(extra or [])
    out = []
    for path in tracked:
        name = path.rsplit("/", 1)[-1]
        if any(fnmatch.fnmatch(name, p) or fnmatch.fnmatch(path, p) for p in pats):
            out.append(path)
    return sorted(out)


def _parse_when(s: str) -> datetime:
    d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def check(repo: str, since_commit: Optional[str] = None, since_time: Optional[str] = None,
          extra: Optional[List[str]] = None) -> StaleResult:
    """since_commit: the commit the snapshot was built from (preferred).
    since_time: when the snapshot was built, if the commit is unknown."""
    if not since_commit and not since_time:
        raise ValueError("give the snapshot's commit or time")
    inputs = find_inputs(repo, extra)
    changes: List[Change] = []
    fmt = "--format=%h%x1f%cI%x1f%s"
    for path in inputs:
        if since_commit:
            out = _git(repo, "log", fmt, f"{since_commit}..HEAD", "--", path)
        else:
            out = _git(repo, "log", fmt, f"--since={since_time}", "--", path)
        for line in out.splitlines():
            commit, when, subject = line.split("\x1f", 2)
            if since_time and _parse_when(when) <= _parse_when(since_time):
                continue  # --since uses commit time loosely; be exact
            changes.append(Change(path, commit, when, subject))
    changes.sort(key=lambda c: c.when)
    ref = f"commit {since_commit}" if since_commit else since_time
    return StaleResult(bool(changes), inputs, changes, ref or "")
