"""Markdown, HTML and JSON output."""
from __future__ import annotations

import html
import json

from .analysis import Report


def _m(minutes: float) -> str:
    if minutes >= 120:
        return f"{minutes / 60:.1f} h"
    return f"{minutes:.0f} min" if minutes >= 1 else f"{minutes * 60:.0f} s"


def _usd(x: float) -> str:
    return f"${x:,.2f}" if x >= 1 else f"${x:.3f}"


def _n(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _s(seconds: float) -> str:
    return f"{seconds / 60:.1f} min" if seconds >= 90 else f"{seconds:.0f} s"


def headline(r: Report) -> list:
    """The few facts worth reading first, as sentences."""
    out = [f"{_n(r.runs, 'run')} and {_n(r.jobs, 'job')} used {_m(r.total_min)} of runner time "
           f"({r.first_run[:10]} to {r.last_run[:10]})."]
    if r.total_min:
        out.append(f"Setup steps (toolchains, dependencies, caches) took {_m(r.setup_min)}, "
                   f"{r.setup_min / r.total_min:.0%} of the total.")
    if r.flaky_jobs:
        out.append(f"{_n(r.flaky_jobs, 'job')} failed and then passed on a retry of the same commit, "
                   f"wasting {_m(r.wasted_min)}.")
    if r.priced_jobs:
        out.append(f"Estimated cost: {_usd(r.github_usd)} on GitHub-hosted runners (per-minute rounding) vs "
                   f"{_usd(r.jog_usd)} at Jog's per-second rates.")
    if r.unpriced_jobs:
        out.append(f"{_n(r.unpriced_jobs, 'job')} on self-hosted, Windows or macOS runners are not priced.")
    return out


def markdown(r: Report, top: int = 10) -> str:
    L = [f"## CI time and cost: {r.repo}", ""]
    L += [f"- {line}" for line in headline(r)]
    L += ["", "| Job | Runner | Runs | Median | p90 | Total | Setup | GitHub | Jog |", "|---|---|--:|--:|--:|--:|--:|--:|--:|"]
    for s in r.job_stats[:top]:
        L.append(f"| {s.workflow} / {s.job} | `{s.runner}` | {s.runs} | {_s(s.median_s)} | {_s(s.p90_s)} | "
                 f"{_m(s.total_min)} | {s.setup_share:.0%} | {_usd(s.github_usd)} | {_usd(s.jog_usd)} |")
    if r.flakes:
        L += ["", "### Failed, then passed on retry", "", "| Job | Commit | Failed attempts | Wasted |", "|---|---|--:|--:|"]
        for f in r.flakes[:top]:
            L.append(f"| {f.workflow} / {f.job} | `{f.head_sha}` | {f.failed_attempts} | {_s(f.wasted_s)} |")
    if r.slow_steps:
        L += ["", "### Slowest steps", "", "| Step | Kind | Times run | Median | Total |", "|---|---|--:|--:|--:|"]
        for st in r.slow_steps[:top]:
            L.append(f"| {st['workflow']}: {st['step']} | {st['category']} | {st['count']} | {_s(st['median_s'])} | "
                     f"{_m(st['total_min'])} |")
    L += ["", "_Prices are estimates; see `--rates`._", ""]
    return "\n".join(L)


CSS = """body{font:14px/1.5 system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1f2328}
h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:2rem}table{border-collapse:collapse;width:100%}
th,td{padding:.35rem .5rem;border-bottom:1px solid #d0d7de;text-align:left}td.n,th.n{text-align:right}
.bar{display:inline-block;height:.7rem;background:#0969da;vertical-align:middle;margin-right:.4rem}
ul.facts li{margin:.2rem 0}.muted{color:#656d76}
@media (prefers-color-scheme:dark){body{background:#0d1117;color:#e6edf3}th,td{border-color:#30363d}.muted{color:#8d96a0}}"""


def to_html(r: Report, top: int = 25) -> str:
    e = html.escape
    rows = []
    for s in r.job_stats[:top]:
        rows.append(f"<tr><td>{e(s.workflow)} / {e(s.job)}</td><td><code>{e(s.runner)}</code></td>"
                    f"<td class=n>{s.runs}</td><td class=n>{_s(s.median_s)}</td><td class=n>{_s(s.p90_s)}</td>"
                    f"<td class=n>{_m(s.total_min)}</td><td class=n>{s.setup_share:.0%}</td>"
                    f"<td class=n>{_usd(s.github_usd)}</td><td class=n>{_usd(s.jog_usd)}</td></tr>")
    total = sum(r.categories.values()) or 1.0
    cats = "".join(
        f"<tr><td>{e(k)}</td><td><span class=bar style='width:{300 * v / total:.0f}px'></span>{_m(v)}</td></tr>"
        for k, v in r.categories.items())
    flakes = "".join(
        f"<tr><td>{e(f.workflow)} / {e(f.job)}</td><td><code>{e(f.head_sha)}</code></td>"
        f"<td class=n>{f.failed_attempts}</td><td class=n>{_s(f.wasted_s)}</td></tr>" for f in r.flakes[:top])
    steps = "".join(
        f"<tr><td>{e(st['workflow'])}: {e(st['step'])}</td><td>{e(st['category'])}</td><td class=n>{st['count']}</td>"
        f"<td class=n>{_s(st['median_s'])}</td><td class=n>{_m(st['total_min'])}</td></tr>" for st in r.slow_steps)
    facts = "".join(f"<li>{e(x)}</li>" for x in headline(r))
    return f"""<!doctype html><html lang=en><meta charset=utf-8><title>CI time and cost: {e(r.repo)}</title>
<style>{CSS}</style><h1>CI time and cost: {e(r.repo)}</h1><ul class=facts>{facts}</ul>
<h2>Jobs</h2><table><tr><th>Job</th><th>Runner</th><th class=n>Runs</th><th class=n>Median</th><th class=n>p90</th>
<th class=n>Total</th><th class=n>Setup</th><th class=n>GitHub</th><th class=n>Jog</th></tr>{''.join(rows)}</table>
<h2>Where step time goes</h2><table>{cats}</table>
<h2>Failed, then passed on retry</h2>{'<table><tr><th>Job</th><th>Commit</th><th class=n>Failed attempts</th><th class=n>Wasted</th></tr>' + flakes + '</table>' if flakes else '<p class=muted>None in this window.</p>'}
<h2>Slowest steps</h2><table><tr><th>Step</th><th>Kind</th><th class=n>Times run</th><th class=n>Median</th><th class=n>Total</th></tr>{steps}</table>
<p class=muted>Prices are estimates from published rates (December 2026); pass --rates to use your own.</p></html>
"""


def to_json(r: Report) -> str:
    return json.dumps(r.to_dict(), indent=2)
