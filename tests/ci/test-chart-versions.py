"""Exercise the chart version guard against temporary Git trees."""

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHECK = Path(__file__).resolve().parents[2] / "scripts/ci/check-chart-versions.py"


class ChartVersions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        for chart in ("onechart", "cron-job"):
            self.write(f"{chart}/Chart.yaml", "version: 0.9.9\n")
            self.write(f"{chart}/templates/app.yaml", "old")
        self.commit()

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True)

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-qm", "test")

    def write(self, name, content):
        path = self.root / "charts" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def check(self, error=None):
        self.commit()
        run = subprocess.run([sys.executable, CHECK, "HEAD^"], cwd=self.root, text=True, capture_output=True)
        if error:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(error, run.stderr)
        else:
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_test_only(self):
        self.write("onechart/tests/app_test.yaml", "fixture")
        self.check()

    def test_increase(self):
        self.write("onechart/templates/app.yaml", "changed")
        self.write("onechart/Chart.yaml", "version: 0.10.0\n")
        self.check()

    def test_each_chart_needs_its_own_increase(self):
        self.write("onechart/Chart.yaml", "version: 0.10.0\n")
        self.write("cron-job/charts/common/templates/_pod.tpl", "new")
        self.check("cron-job/Chart.yaml")

    def test_deleted_template(self):
        (self.root / "charts/onechart/templates/app.yaml").unlink()
        self.check("onechart/Chart.yaml")

    def test_no_downgrade_or_build_only_change(self):
        for version in ("0.8.0", "0.8.0+build"):
            self.write("cron-job/Chart.yaml", f"version: {version}\n")
            self.check("cron-job/Chart.yaml")


if __name__ == "__main__":
    unittest.main()
