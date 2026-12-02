import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from publish_daily_report import publish


class DailyReportTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.report = Path(directory.name) / "report.md"
        self.report.write_text("Compatibility results\n")
        self.operations = []
        self.issues = []
        self.write_error = False

    def issue(self, number, title, login="github-actions[bot]"):
        self.issues.append({"number": number, "title": title, "user": {"login": login}})

    def gh(self, *args):
        if args[:2] == ("api", "--paginate"):
            return json.dumps([self.issues])
        if args[0] == "api":
            return '{"created_at":"2026-12-02T15:50:18Z"}'
        self.operations.append(args)
        if "--body-file" in args:
            self.body = Path(args[-1]).read_text()
            if self.write_error:
                raise subprocess.CalledProcessError(1, args)
        return ""

    def publish(self, kind="std"):
        with patch("publish_daily_report.gh", self.gh):
            publish(kind, self.report, "example/ci", "https://github.com", "123")

    def test_delayed_report_uses_creation_date_and_retires_previous_report(self):
        self.issue(100, "[STD daily] 2026-12-01")
        self.issue(101, "[STD daily] 2026-12-01", login="contributor")
        self.issue(102, "[GOROOT periodic] 2026-12-01")
        self.publish()
        self.assertIn("[STD daily] 2026-12-02", self.operations[0])
        self.assertIn("2026-12-02 23:50 Asia/Shanghai", self.body)
        self.assertEqual([("issue", "close", "100", "--repo", "example/ci")], self.operations[1:])

    def test_same_day_rerun_updates_existing_report(self):
        self.issue(100, "[GOROOT periodic] 2026-12-02")
        self.publish("goroot")
        self.assertEqual(1, len(self.operations))
        self.assertEqual(("issue", "edit", "100"), self.operations[0][:3])

    def test_older_rerun_leaves_newer_report_open(self):
        self.issue(101, "[STD daily] 2026-12-03")
        self.publish()
        self.assertEqual([], self.operations)

    def test_publication_failure_leaves_previous_report_open(self):
        self.issue(100, "[STD daily] 2026-12-01")
        self.write_error = True
        with self.assertRaises(subprocess.CalledProcessError):
            self.publish()
        self.assertEqual(["create"], [args[1] for args in self.operations])
