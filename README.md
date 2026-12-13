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

## See it run

These images come from a real run against the last 120 days of
`RyGuy108/inventory-cloud-service` (127 workflow runs, 218 jobs).

![Terminal output of ci-lens fetch, report and stale](docs/images/cli-run.png)

1. **Setup share:** setup steps (toolchains, dependencies, caches) took 100 min, 27% of the 6.3 runner hours.
2. **Cost:** $2.86 with GitHub's per-minute rounding against $0.450 at per-second rates.
3. **Top job:** `Verify / application` ran 85 times, with a median of 3.0 min and a p90 of 4.3 min.
4. **Stale snapshot:** `pom.xml` (added with `--input`) changed twice since commit `c19ae9d`, the first time in the Jackson BOM update.
5. **Exit code:** `--fail-if-stale` exits 1, so a workflow can rebuild only when needed.

![HTML report header and jobs table](docs/images/report-jobs.png)

1. **Headline:** runner time, setup share, retries and estimated cost for the whole window.
2. **Job:** workflow and job name; one row per job and runner.
3. **Median and p90:** typical and slow-case duration per run.
4. **Setup:** share of that job's step time spent on setup.
5. **Cost:** GitHub's billed price next to Jog's per-second estimate.

![HTML report step categories and retried failures](docs/images/report-steps.png)

1. **Where step time goes:** every step sorted into test, setup, build, checkout, lint, overhead and other.
2. **Setup:** 100 min, almost as much as the tests themselves.
3. **Failed, then passed on retry:** one `Verify / application` attempt failed on commit `9cd0bd0` and passed on a retry, wasting 1.6 min.

Reproduce with `ci-lens fetch OWNER/REPO --days 120` and `ci-lens report --html report.html`, then
`ci-lens stale --since-commit SHA --input pom.xml --db ci-lens.db --fail-if-stale` inside a full clone.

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
