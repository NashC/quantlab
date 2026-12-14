"""Offline study navigation and integrity checks."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from quantlab.study_bridge import _card
from quantlab.workspace_examples import completed, example, mixed
from quantlab.workspace_index import local_href, render


class WorkspaceIndexTests(unittest.TestCase):
    def test_links_stay_scoped_to_the_selected_question(self):
        cards = mixed()
        html = render(cards, dict(registry="../registry/index.html", review="review.html", command="command.html",
                                  designer="designer.html", Q1="Q1.html", Q2="Q2.html"))
        header, first, second = html.split('<section id="study-')
        self.assertIn('href="../registry/index.html"', header)
        self.assertIn("Synthetic rehearsal", header)
        self.assertNotIn("designer.html", first)
        self.assertNotIn("command.html", second)
        for card, section, link, method in zip(cards, [first, second], ["command", "designer"],
                                               ["Adjusted closes", "Reconstructed returns"], strict=True):
            q = card["question"]
            self.assertIn(card["next_step"], section)
            self.assertIn(f'href="{link}.html"', section)
            self.assertIn(f'href="review.html#{q}"', section)
            self.assertIn(f'href="{q}.html"', section)
            self.assertIn(method, section)
            for value in (card["revision"], card["fingerprint"], *card["pins"].values()):
                self.assertIn(value, section)
        self.assertNotIn("<script", html)
        self.assertIn("default-src 'none'", html)

    def test_missing_reports_and_pending_review_have_no_implied_approval_or_score(self):
        self.assertIn("Evidence missing", render([example("Q1", "MISSING"), example("Q2", "MISSING")], {}))
        html = render([example("Q1", "REPLAY_FAILED"), completed("Q2", disagreement=True)], {})
        self.assertIn("Price paths under review", html)
        self.assertIn("Replay failed", html)
        self.assertIn("Combined evidence review · Unavailable", html)
        self.assertNotIn("ending_wealth_usd", html)
        self.assertNotIn("Replay verified", html)
        self.assertNotIn('href="review.html', html)

    def test_renderer_escapes_finding_text_and_keeps_repeated_findings_available(self):
        _, second = mixed()
        first = _card("Q1", "BLOCKED", pins=mixed()[0]["pins"], issues=["A", "B", "C", "<img src=x>", "D"],
                      revision="synthetic", synthetic=True)
        html = render([first, second], {})
        self.assertIn("2 more findings", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertNotIn("<img", html)

    def test_rejects_swapped_changed_and_unrelated_studies(self):
        first, second = mixed()
        for pair in ([second, first], [first, first], [first, example("Q2", "MISSING")],
                     [first, dict(second, status="REGISTERED")]):
            with self.assertRaises(ValueError):
                render(pair, {})
        for key in ("review", "snapshot"):
            altered = _card("Q2", "OWNER_REVIEW", revision="synthetic", synthetic=True,
                            pins=second["pins"] | {key: "f" * 64})
            with self.assertRaises(ValueError):
                render([first, altered], {})
        for revision, synthetic in [("other", True), ("synthetic", False)]:
            altered = _card("Q2", "OWNER_REVIEW", revision=revision, synthetic=synthetic, pins=second["pins"])
            with self.assertRaises(ValueError):
                render([first, altered], {})

    def test_rejects_external_or_ambiguous_links(self):
        for href in (None, "https://host/x.html", "data:,x.html", "javascript:x.html", "file:///x.html", "//host/x.html",
                     "/x.html", "%2F%2Fhost/x.html", "%5C%5Chost/x.html", "x.html?q=t.html", "a.html#b.html",
                     "y/../x.html", "\tjavascript:x.html", "a%00.html", 'x"onclick="y.html', "x.pdf"):
            with self.subTest(href=href), self.assertRaises(ValueError):
                render(mixed(), {"registry": href})
        with self.assertRaises(ValueError):
            render(mixed(), {"unexpected": "other.html"})

    def test_local_export_paths_are_encoded_and_checked(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        index = root / "workspace" / "index.html"
        index.parent.mkdir()
        index.touch()
        review = root / 'review #1? 40%.html'
        review.touch()
        self.assertEqual(local_href(index, review), "../review%20%231%3F%2040%25.html")
        link = root / "alias.html"
        link.symlink_to(review)
        text = root / "report.txt"
        text.touch()
        for other in (index, link, root, root / "absent.html", text):
            with self.subTest(path=other), self.assertRaises(ValueError):
                local_href(index, other)
