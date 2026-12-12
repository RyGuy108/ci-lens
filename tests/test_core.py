import json
import os
import subprocess
import tempfile
import unittest

from cilens import analysis, github, pricing, report, stale, store
from cilens.classify import BUILD, CHECKOUT, LINT, OTHER, OVERHEAD, SETUP, TEST, category
from tests.fake import job, run


class ClassifyTest(unittest.TestCase):
    def test_categories(self):
        cases = {
            "Set up job": OVERHEAD, "Post Run actions/checkout@v4": OVERHEAD, "Run actions/checkout@v4": CHECKOUT,
            "Set up Node.js": SETUP, "Run actions/setup-python@v5": SETUP, "Install dependencies": SETUP,
            "Run npm ci": SETUP, "Restore cache": SETUP, "Run yarn build": BUILD, "Build": BUILD,
            "Run pytest -q": TEST, "Run npm test": TEST, "Run ruff check .": LINT, "Upload artifact": OTHER,
        }
        for name, want in cases.items():
            self.assertEqual(category(name), want, name)


class PricingTest(unittest.TestCase):
    def setUp(self):
        self.rates = pricing.load_rates(None)

    def test_rounding_and_sizes(self):
        self.assertAlmostEqual(pricing.github_cost(61, 2, self.rates), 0.012)  # two billed minutes
        self.assertAlmostEqual(pricing.jog_cost(61, 2, self.rates), 61 / 60 * 0.0012)
        self.assertAlmostEqual(pricing.jog_cost(60, 6, self.rates), 0.0044)  # next size up: 8 vCPU
        self.assertEqual(pricing.cores(["ubuntu-24.04-16core"], self.rates), 16)
        self.assertEqual(pricing.cores(["jog-4vcpu"], self.rates), 4)
        self.assertEqual(pricing.cores(["ubuntu-latest"], self.rates), 2)

    def test_kinds(self):
        self.assertEqual(pricing.kind(["self-hosted", "linux"]), "self-hosted")
        self.assertEqual(pricing.kind(["macos-14"]), "github-other-os")
        self.assertEqual(pricing.kind(["jog-8vcpu"]), "jog")

    def test_override(self):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump({"github_per_core_minute": 0.004}, f)
        self.addCleanup(os.unlink, f.name)
        self.assertEqual(pricing.load_rates(f.name)["github_per_core_minute"], 0.004)


class AnalysisTest(unittest.TestCase):
    def setUp(self):
        self.db = store.connect(":memory:")
        # Run 1: test passes. Run 2: test fails, retried, passes (flaky). Run 3: lint on macOS.
        store.save_run(self.db, "o/r", run(1), [job(11, 1, minutes=5)])
        store.save_run(self.db, "o/r", run(2, attempt=2, sha="fff0000"), [
            job(21, 2, attempt=1, conclusion="failure", minutes=4, sha="fff0000"),
            job(22, 2, attempt=2, minutes=6, sha="fff0000"),
        ])
        store.save_run(self.db, "o/r", run(3, day=2), [job(31, 3, name="lint", minutes=3, labels=["macos-14"], day=2)])
        self.addCleanup(self.db.close)
        self.r = analysis.build(self.db, pricing.load_rates(None))

    def test_totals(self):
        self.assertEqual((self.r.runs, self.r.jobs), (3, 4))
        self.assertAlmostEqual(self.r.total_min, 18.0)
        self.assertEqual((self.r.priced_jobs, self.r.unpriced_jobs), (3, 1))
        self.assertAlmostEqual(self.r.github_usd, (5 + 4 + 6) * 0.006)
        self.assertAlmostEqual(self.r.jog_usd, (5 + 4 + 6) * 0.0012)

    def test_setup_share(self):
        # Each job spends 2 minutes on "Install dependencies".
        self.assertAlmostEqual(self.r.setup_min, 8.0)
        test = next(s for s in self.r.job_stats if s.job == "test")
        self.assertAlmostEqual(test.setup_share, 6 / 15)
        self.assertEqual(test.runs, 2)
        self.assertEqual(test.attempts, 3)

    def test_flaky(self):
        self.assertEqual(self.r.flaky_jobs, 1)
        f = self.r.flakes[0]
        self.assertEqual((f.run_id, f.head_sha, f.failed_attempts, f.wasted_s), (2, "fff0000", 1, 240.0))
        self.assertEqual(self.r.retried_jobs, 1)

    def test_known_run_skips_refetch(self):
        self.assertTrue(store.known_run(self.db, {"id": 2, "run_attempt": 2}))
        self.assertFalse(store.known_run(self.db, {"id": 2, "run_attempt": 3}))
        self.assertFalse(store.known_run(self.db, {"id": 99}))

    def test_reports_render(self):
        md = report.markdown(self.r)
        self.assertIn("failed and then passed on a retry", md)
        self.assertIn("| CI / test |", md)
        page = report.to_html(self.r)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertIn("Failed, then passed on retry", page)
        self.assertEqual(json.loads(report.to_json(self.r))["flaky_jobs"], 1)

    def test_html_escapes_names(self):
        store.save_run(self.db, "o/r", run(4), [job(41, 4, name="<script>x</script>")])
        page = report.to_html(analysis.build(self.db, pricing.load_rates(None)))
        self.assertNotIn("<script>x", page)

    def test_export_for_bench_sentinel(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "h.csv")
            n = analysis.export_history(self.db, path)
            with open(path) as f:
                rows = f.read().splitlines()
        self.assertEqual(n, 3)  # successful jobs only
        self.assertEqual(rows[0], "series,value,order,label,direction,fp.runner")
        self.assertIn("CI / test,300,", rows[1])


class GitHubClientTest(unittest.TestCase):
    def test_paging_and_query(self):
        calls = []

        def fetch(url):
            calls.append(url)
            page = int(url.rsplit("page=", 1)[1])
            n = 100 if page == 1 else 3
            return {"workflow_runs": [{"id": page * 1000 + i} for i in range(n)]}

        got = list(github.runs(fetch, "o/r", "2026-12-01"))
        self.assertEqual(len(got), 103)
        self.assertEqual(len(calls), 2)
        self.assertIn("created=%3E%3D2026-12-01", calls[0])
        self.assertIn("status=completed", calls[0])

    def test_jobs_include_every_attempt(self):
        urls = []
        list(github.jobs(lambda u: urls.append(u) or {"jobs": []}, "o/r", 7))
        self.assertIn("/actions/runs/7/jobs?filter=all&per_page=100&page=1", urls[0])


class StaleTest(unittest.TestCase):
    def git(self, *args):
        return subprocess.run(["git", "-C", self.dir, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, path, text, msg, when):
        with open(os.path.join(self.dir, path), "w") as f:
            f.write(text)
        self.git("add", path)
        env = dict(os.environ, GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)
        subprocess.run(["git", "-C", self.dir, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", msg],
                       check=True, env=env)
        return self.git("rev-parse", "--short", "HEAD")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.git("init", "-q")
        self.snap = self.commit("package-lock.json", "{}", "lock v1", "2026-12-01T00:00:00+00:00")
        self.commit("README.md", "hi", "docs only", "2026-12-02T00:00:00+00:00")

    def test_fresh_when_only_docs_changed(self):
        res = stale.check(self.dir, since_commit=self.snap)
        self.assertFalse(res.stale)
        self.assertEqual(res.inputs, ["package-lock.json"])

    def test_stale_after_lockfile_change(self):
        self.commit("package-lock.json", '{"a":1}', "bump deps", "2026-12-03T00:00:00+00:00")
        res = stale.check(self.dir, since_commit=self.snap)
        self.assertTrue(res.stale)
        self.assertEqual([c.subject for c in res.changes], ["bump deps"])
        res = stale.check(self.dir, since_time="2026-12-02T12:00:00+00:00")
        self.assertTrue(res.stale)
        res = stale.check(self.dir, since_time="2026-12-04T00:00:00+00:00")
        self.assertFalse(res.stale)

    def test_extra_inputs(self):
        os.makedirs(os.path.join(self.dir, "scripts"))
        self.commit("scripts/setup.sh", "echo", "setup script", "2026-12-03T00:00:00+00:00")
        self.assertFalse(stale.check(self.dir, since_commit=self.snap).stale)
        self.assertTrue(stale.check(self.dir, since_commit=self.snap, extra=["scripts/setup.sh"]).stale)


if __name__ == "__main__":
    unittest.main()
