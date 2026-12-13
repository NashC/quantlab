"""The interactive builder is a standalone synthetic view with no archive access."""

import io
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from quantlab.cli import main
from quantlab.history_coverage import STARTS


class PortfolioViewTest(unittest.TestCase):
    def cli(self, *args):
        with (patch("quantlab.cli._archive", side_effect=AssertionError("archive accessed")),
              patch.object(sys, "argv", ["quantlab", "dashboard", "--portfolio", *args]),
              redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO())):
            main()

    def test_private_standalone_view_and_exclusive_destination(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        page = directory / "comparison.html"
        self.cli("--out", str(page))
        self.assertEqual(page.stat().st_mode & 0o777, 0o600)
        original = page.read_text()
        self.assertEqual(original.count('id="portfolio-data"'), 1)
        payload = json.loads(original.split('id="portfolio-data"', 1)[1].split(">", 1)[1].split("</script>", 1)[0])
        self.assertEqual(payload["symbols"], sorted(STARTS))
        self.assertIn("synthetic", original.lower())
        with self.assertRaises(SystemExit):
            self.cli("--out", str(page))
        self.assertEqual(page.read_text(), original)
        self.assertEqual(list(directory.iterdir()), [page])

    def test_mutually_exclusive_with_archived_sources_and_linked_exports(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        for args in (("--run", "abc"), ("--registry",), ("--pages", str(directory / "views"))):
            with self.subTest(args=args), self.assertRaises(SystemExit):
                self.cli(*args)
        self.assertEqual(list(directory.iterdir()), [])
