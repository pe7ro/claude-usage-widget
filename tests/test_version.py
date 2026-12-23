# SPDX-FileCopyrightText: 2026 pe7ro
# SPDX-License-Identifier: MIT
"""The widget's version is the newest one in the changelog."""

import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Version(unittest.TestCase):
    def test_metadata_and_changelog_agree(self):
        metadata = json.loads((ROOT / "plasmoid" / "package" / "metadata.json").read_text(encoding="utf-8"))
        versions = re.findall(r"(?m)^## (\d+\.\d+\.\d+) ", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        self.assertEqual(metadata["KPlugin"]["Version"], versions[0])


if __name__ == "__main__":
    unittest.main()
