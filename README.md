# ci-lens

Shows where a repo's GitHub Actions time and money go, and whether a pre-built
environment has gone stale.

```
$ ci-lens fetch OWNER/REPO --days 30
$ ci-lens report --html report.html
```

The report answers:

- **Which jobs cost the most**, with median and p90 time per job.
- **How much is setup.** Steps are sorted into checkout, setup (toolchains,
  dependencies, caches), build, test and lint, so you can see the share spent
  installing things before any real work starts.
- **Which jobs are flaky.** A job that failed and then passed on a retry of the
  same commit is counted as flaky, with the minutes the failed attempts burned.
- **What it costs.** GitHub bills each job rounded up to a whole minute; the
  report puts that next to per-second pricing at Jog's published rates. Rates
  are estimates you can override with `--rates rates.json`.

Self-hosted, Windows and macOS jobs are timed but not priced.

## Is the snapshot stale?

Devboxes, CI caches and Docker images are fast only while they match the
lockfiles they were built from. `ci-lens stale` lists the setup inputs a repo
tracks (lockfiles, `.nvmrc`, `Dockerfile` and more, plus any `--input` you add)
and the commits that changed them since the snapshot:

```
$ ci-lens stale --since-commit 3f2a9c1 --db ci-lens.db
Stale: 1 setup input(s) changed since commit 3f2a9c1.
  package-lock.json: 9b1e044 2026-12-11T18:02:11-06:00 bump vite to 6.2
In CI, setup steps take about 1.8 min per job; machines started from this snapshot redo that work until it is rebuilt.
```

With `--fail-if-stale` it exits 1, so a workflow can rebuild only when needed
([example](examples/snapshot-check.yml)).

## Trends

`ci-lens export --csv history.csv` writes job durations in the CSV format of
[bench-sentinel](https://github.com/RyGuy108/bench-sentinel), which finds the
commit where a job got slower.

## Notes

- Needs `GITHUB_TOKEN` (or `GH_TOKEN`) with read access to Actions. Fetching is
  incremental and waits out rate limits.
- Data stays in a local SQLite file (`ci-lens.db`).
- No dependencies beyond Python 3.9. [Weekly report workflow](examples/ci-lens-weekly.yml).

## Tests

```bash
python -m unittest discover -s tests -t .
```
