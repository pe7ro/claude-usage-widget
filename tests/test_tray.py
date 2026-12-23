# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""The Windows tray's text (windows/claude-usage-tray.ps1 -Print), in every PowerShell there is:
5.1 as `powershell` and 7 as `pwsh`. Without one the tests skip. Only ASCII is compared, since
5.1 prints in the console's code page."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_SCRIPT = ROOT / "claude-usage" / "claude_usage.py"
SHELLS = [shell for shell in ("powershell", "pwsh") if shutil.which(shell)]


@unittest.skipUnless(SHELLS, "no PowerShell")
class Print(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.now = time.time()
        self.env = dict(os.environ, LOCALAPPDATA=str(self.root),
                        CLAUDE_USAGE_STATE_DIR=str(self.root / "state"),
                        CLAUDE_USAGE_CLAUDE=str(self.root / "no-claude"))

    def record(self, five_used, resets_in):
        status = json.loads((ROOT / "tests" / "fixtures" / "full.json").read_text(encoding="utf-8"))
        status["rate_limits"] = {
            "five_hour": {"used_percentage": five_used, "resets_at": self.now + resets_in},
            "seven_day": {"used_percentage": 12.0, "resets_at": self.now + 3 * 86400 + 3 * 3600 + 1800}}
        subprocess.run([sys.executable, str(CLAUDE_SCRIPT), "statusline"], input=json.dumps(status).encode(),
                       env=self.env, check=True)

    def tray(self, *args):
        """The printed lines, per PowerShell."""
        for shell in SHELLS:
            run = subprocess.run([shell, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                  str(ROOT / "windows" / "claude-usage-tray.ps1"), "-Print",
                                  "-Python", sys.executable, *args],
                                 env=self.env, capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
            out = run.stdout.decode("utf-8", "replace")
            with self.subTest(shell=shell):
                self.assertEqual((run.returncode, run.stderr.decode("utf-8", "replace")), (0, ""), out)
                yield out

    def test_limits_and_session(self):
        self.record(74.4, 2 * 3600 + 13 * 60 + 30)
        for out in self.tray("-Script", str(CLAUDE_SCRIPT)):
            self.assertRegex(out, r"(?m)^icon: +74 \(warn\)")
            self.assertRegex(out, r"(?m)^tooltip: Claude 5h 74% \(2h 1[23]m\).+7d 12% \(3d 3h\)")
            self.assertRegex(out, r"(?m)^5 hours: 74%.+resets .+in 2h 1[23]m")
            self.assertRegex(out, r"(?m)^example-app.+Opus.+19% used.+810k free of 1M")
            self.assertNotIn("Codex", out)  # without the helper

    def test_after_a_reset(self):
        self.record(74.4, -60)
        for out in self.tray("-Script", str(CLAUDE_SCRIPT)):
            self.assertRegex(out, r"(?m)^icon: .+\(none\)")
            self.assertRegex(out, r"(?m)^5 hours: reset at .+no reading since")

    def test_codex(self):
        helper = self.root / "codex_usage.py"
        limit = {"used_percentage": 31, "resets_at": self.now + 3630, "as_of": self.now, "expired": False}
        helper.write_text("print(%r)" % json.dumps({
            "version": 1, "available": True, "status": "ok", "error": None,
            "limits": {"five_hour": limit, "seven_day": None}}), encoding="utf-8")
        for out in self.tray("-Script", str(CLAUDE_SCRIPT), "-CodexScript", str(helper)):
            self.assertRegex(out, r"(?ms)^Codex plan limits\r?$.*^5 hours: 31%.+^7 days: no reading yet")

    def test_no_recorder(self):
        for out in self.tray("-Script", str(self.root / "missing.py")):
            self.assertRegex(out, r"(?m)^icon: +! \(critical\)")
            self.assertIn("claude_usage.py not found", out)


if __name__ == "__main__":
    unittest.main()
