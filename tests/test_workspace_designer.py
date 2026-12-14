"""Draft files can describe a proposal without changing the archive or a registration."""

import json
import unittest
from unittest.mock import patch

import test_research_workflow as fixtures
from quantlab import research_workflow, study_bridge as bridge, study_registration, workspace_designer as editor
from quantlab.codec import digest, json_bytes
from quantlab.workspace_examples import example, mixed


class DraftTests(unittest.TestCase):
    def setUp(self):
        self.body = editor.draft(mixed()[1])

    def test_practice_is_exportable_but_cannot_be_bound(self):
        config = editor.check(None, json_bytes(self.body))
        self.assertEqual(config, bridge.q2_config())
        config["fee_bp"] = "1.25"
        self.assertEqual(editor.check(None, json_bytes(dict(self.body, config=config))), config)
        with self.assertRaisesRegex(ValueError, "non-synthetic"):
            editor.check(None, json_bytes(self.body), release="a" * 64)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            editor.check(None, b'{"schema":1,"schema":1}')

    def test_existing_registrations_and_treasury_are_immutable(self):
        for card in (example("Q1", "OWNER_REVIEW"), example("Q2", "REGISTERED"), example("Q2", "REPLAY_FAILED")):
            with self.subTest(stage=card["status"]):
                html = editor.render(card)
                self.assertNotIn("<form", html)
                self.assertNotIn("<script", html)
                with self.assertRaisesRegex(ValueError, "read-only"):
                    editor.check(None, json_bytes(dict(self.body, handoff=card)))
        for update in (dict(decision="register"), dict(registration_sha256="b" * 64), dict(schema=True)):
            with self.assertRaisesRegex(ValueError, "designer draft"):
                editor.check(None, json_bytes(self.body | update))

    def test_reject_invalid_holdings_schedules_and_handled_scope_changes(self):
        for change in (dict(weights={"SPY": "0.4", "BIL": "0.4"}), dict(frequency="annual"),
                       dict(weights={"SPY": "0.3", "BIL": "0.7"}), dict(weights={"IEF": "1"})):
            body = editor.draft(mixed()[1])
            body["config"]["portfolios"]["spy40"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                editor.check(None, json_bytes(body))
        self.body["handoff"]["scope"]["through"] = "2020-03-20"
        with self.assertRaisesRegex(ValueError, "handoff"):
            editor.check(None, json_bytes(self.body))

    def test_untrusted_content_remains_text(self):
        markup = '"><script>alert("draft")</script>'
        card = bridge._card("Q2", "BLOCKED", revision="test", synthetic=True,
                            pins=mixed()[1]["pins"], issues=[markup])
        self.assertNotIn(markup, editor.render(card))

    def test_release_replayed_and_owner_fields_stay_blank(self):
        self.enterContext(patch.object(editor, "_provenance", return_value={"dirty": False, "commit": "test"}))
        fixture = fixtures.WorkflowTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.inputs["symbols"] = ["BIL", "SPY"]
        release = fixture.build()
        report = fixture.check()
        pins = dict(snapshot=fixture.primary, qualification=digest(json_bytes(report)), review="b" * 64)

        def bind(status, **changes):
            card = bridge._card("Q2", status, revision="test", pins=pins | changes)
            return editor.check(fixture.home, json_bytes(editor.draft(card)), release=release)

        with self.assertRaisesRegex(ValueError, "scope"):
            bind("OWNER_REVIEW")  # Two fixture sessions cannot cover the actual window.
        with patch.object(study_registration, "LAST", fixture.inputs["through"]):
            expected = research_workflow.plan_template(release, bridge.q2_config())
            self.assertEqual(bind("OWNER_REVIEW"), expected)
            self.assertEqual(bind("APPROVED", release=release), expected)
            for state in (dict(dirty=True, commit="test"), dict(dirty=False, commit="other")):
                with patch.object(editor, "_provenance", return_value=state), self.assertRaisesRegex(
                        ValueError, "clean revision"):
                    bind("OWNER_REVIEW")
            self.assertFalse((fixture.home / "history/registrations").exists())
            self.assertEqual(len(list((fixture.home / "history/research").iterdir())), 1)
            with self.assertRaisesRegex(ValueError, "eligible"):
                bind("BLOCKED")
            with self.assertRaisesRegex(ValueError, "selected release"):
                bind("APPROVED", release="d" * 64)
            for field in ("snapshot", "qualification"):
                with self.assertRaisesRegex(ValueError, "snapshot"):
                    bind("OWNER_REVIEW", **{field: "f" * 64})
            (fixture.home / "history/objects" / report["artifacts"]["panel"]).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                bind("OWNER_REVIEW")
