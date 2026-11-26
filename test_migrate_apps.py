import json
import contextlib
import io
from pathlib import Path
import plistlib
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import migrate_apps as m


def cask(token="example", **extra):
    return dict(token=token, artifacts=[{"app": ["Example.app"],
                                        "target": "/Applications/Example.app"}], **extra)


class MigrationTests(unittest.TestCase):
    def test_apply_hides_skips_and_report_can_show_or_export_them(self):
        rows = [
            {"app": "/Applications/Example.app", "status": "candidate", "casks": ["example"]},
            {"app": "/Applications/Skipped.app", "status": "managed", "casks": ["skipped"]},
        ]
        with tempfile.TemporaryDirectory() as root:
            catalog = Path(root) / "catalog.json"
            catalog.write_text("[]")
            report = Path(root) / "output.json"
            cases = [(["--apply", "--yes"], False),
                     (["--report"], True),
                     (["--apply", "--yes", "--report", str(report)], True)]
            for flags, full in cases:
                output = io.StringIO()
                with patch.object(m.sys, "argv", ["migrate_apps.py", "--catalog", str(catalog), *flags]), \
                        patch.object(m.sys, "platform", "darwin"), \
                        patch.object(m.shutil, "which", return_value="/brew"), \
                        patch.object(m.os, "geteuid", return_value=501), \
                        patch.object(m, "brew", return_value='{"casks": []}'), \
                        patch.object(m, "plan", return_value=rows), \
                        patch.object(m, "migrate"), contextlib.redirect_stdout(output):
                    self.assertFalse(m.main())
                self.assertEqual("Skipped.app" in output.getvalue(), full)
                self.assertIn("Example.app", output.getvalue())
            self.assertEqual(json.loads(report.read_text()), rows)

    def test_ambiguity_and_installed_receipt(self):
        apps = [Path("/nonexistent/Example.app")]
        catalog = [cask(), cask("example@beta")]
        self.assertEqual(m.plan(apps, catalog, [])[0]["status"], "ambiguous")
        self.assertEqual(m.plan(apps, catalog, [catalog[1]])[0]["status"], "managed")

    def test_installer_and_hooks_are_not_automatic(self):
        for artifact in ({"pkg": ["Example.pkg"]}, {"preflight": []}):
            candidate = cask()
            candidate["artifacts"].append(artifact)
            self.assertFalse(m.simple(candidate))

    def test_browser_shortcut_is_never_a_native_candidate(self):
        with tempfile.TemporaryDirectory() as root:
            app = Path(root) / "Example.app"
            (app / "Contents").mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as stream:
                plistlib.dump({"CrAppModeShortcutURL": "https://example.com"}, stream)
            self.assertEqual(m.plan([app], [cask()], [])[0]["status"],
                             "browser web app")

    def test_download_failure_leaves_original_in_place(self):
        with tempfile.TemporaryDirectory() as root:
            app = Path(root) / "Example.app"
            (app / "Contents").mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as stream:
                plistlib.dump({"CFBundleExecutable": "Example"}, stream)
            with patch.object(m, "brew", side_effect=[
                    json.dumps({"casks": [cask()]}),
                    subprocess.CalledProcessError(1, "brew fetch")]), patch.object(
                    m.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                with self.assertRaises(subprocess.CalledProcessError):
                    m.migrate(app, "example")
            self.assertTrue((app / "Contents/Info.plist").exists())
            self.assertFalse((Path(root) / ".homebrew-migration-backups").exists())

    def test_failed_install_restores_original_and_preserves_partial(self):
        with tempfile.TemporaryDirectory() as root:
            app = Path(root) / "Example.app"
            (app / "Contents").mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as stream:
                plistlib.dump({"CFBundleExecutable": "Example"}, stream)
            (app / "original").touch()

            def fake_brew(*args):
                if args[0] == "info":
                    return json.dumps({"casks": [cask()]})
                if args[0] == "install":
                    app.mkdir()
                    (app / "partial").touch()
                    raise subprocess.CalledProcessError(1, "brew")
                return ""

            with patch.object(m, "brew", side_effect=fake_brew), patch.object(
                    m.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
                with self.assertRaises(subprocess.CalledProcessError):
                    m.migrate(app, "example")
            self.assertTrue((app / "original").exists())
            self.assertEqual(len(list(Path(root).glob(
                ".homebrew-migration-backups/*/Example.app.failed/partial"))), 1)


if __name__ == "__main__":
    unittest.main()
