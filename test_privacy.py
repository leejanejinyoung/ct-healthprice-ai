"""Synthetic identifiers only. No external calls or real patient records."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import medication5 as med
from privacy import NOTICE, contains_identifier


class PrivacyTests(TestCase):
    def test_common_identifiers(self):
        for text in (
            "My member ID is TEST-ONLY", "policy # TEST", "patient id: SAMPLE",
            "MRN123456", "DOB 01/02/2000", "2000-01-02", "January 2, 2000",
            "999-00-0000", "999000000", "My name is Example Person",
            "555-010-0000", "(202) 555-0100", "+1 202 555 0100",
            "someone@example.invalid", "１２３ Example Street", "m\u200brn: X",
            "Member\nnumber TEST", "Advil for patient: Example",
        ):
            with self.subTest(text=text):
                self.assertTrue(contains_identifier(text))

    def test_public_lookups(self):
        for text in (
            "CPT 72148", "CPT 47562 at Hartford Hospital", "1", "Commercial",
            "How much is a lumbar MRI with ConnectiCare?", "Advil 200 mg",
            "St. Vincent’s Medical Center", "Medicare Advantage", "Cancel",
            "Can I see CPT 72148 and 72149?", "acetaminophen 500 mg tablet",
        ):
            with self.subTest(text=text):
                self.assertFalse(contains_identifier(text))

    def test_medication_form(self):
        row = SimpleNamespace(source="demo", hospital="Example Hospital")
        with patch.object(med, "FILE", Path(__file__)), \
             patch.object(med, "read_data", return_value=([row], {}, {}, {})), \
             patch.object(med, "search", return_value=([], None)) as search:
            app = AppTest.from_string("import medication5 as med\nmed.main()").run()
            for term in ("00002-4182-30", "12345678901", "Advil", "Member ID TEST-ONLY"):
                app.text_input[0].set_value(term)
                next(b for b in app.button if b.label == "Find prices").click().run()
                self.assertFalse(app.exception)
            self.assertEqual([c.args[1] for c in search.call_args_list],
                             ["00002-4182-30", "12345678901", "Advil"])
            self.assertIn(NOTICE, [w.value for w in app.warning])
            self.assertNotIn("request_med", app.session_state)
            self.assertFalse(app.text_input[0].value)
