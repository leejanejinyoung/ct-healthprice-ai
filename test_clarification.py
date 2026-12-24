"""Offline tests. Run beside ai_engine.py with python test_clarification.py."""
import json
import runpy
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch


class Clarification(unittest.TestCase):
    def setUp(self):
        self.api = MagicMock()
        self.conv = MagicMock()
        self.conv.create_conversation_state.side_effect = lambda: dict(
            pending_selection=None, payer_name=None, plan_name=None,
            billing_code=None, billing_code_type=None)
        self.db = MagicMock()
        modules = dict(conversation=self.conv, query_tools=self.db,
                       openai=MagicMock(), dotenv=MagicMock())
        with patch.dict("sys.modules", modules), patch.dict("os.environ", OPENAI_API_KEY="dummy"):
            engine = runpy.run_path(str(Path(__file__).with_name("ai_engine.py")))
        engine["client"].responses.create = self.api
        self.conv.get_conversation_context.return_value = {}
        self.ask = engine["ask_ai"]
        self.state = dict(pending_selection=None, pricing_results=["old"])
        self.api.return_value = SimpleNamespace(output=[], output_text="done")

    def test_change_procedure_before_number(self):
        self.ask("How much does a lumbar MRI cost?", self.state)
        menu = self.ask("How much does a colonoscopy cost?", self.state)
        self.assertIn("45380", menu)
        self.assertNotIn("72149", menu)
        self.api.assert_not_called()
        self.ask("2", self.state)
        args = self.api.call_args.kwargs
        self.assertIn("CPT 45380", args["instructions"])
        self.assertNotIn("MRI", args["input"][0]["content"])

    def test_interrupt_plan_with_full_question(self):
        self.state.update(pending_selection={"options": [1]}, payer_name="ConnectiCare",
                          billing_code="72148", plan_name="Commercial")
        q = "How much does a lumbar MRI without contrast cost?"
        self.assertEqual(self.ask(q, self.state), "done")
        self.conv.resolve_plan_selection.assert_not_called()
        for key in ("pending_selection", "payer_name", "plan_name", "billing_code"):
            self.assertIsNone(self.state[key])
        self.assertEqual(self.api.call_args.kwargs["input"][0]["content"], q)

    def test_replace_plan_with_procedure_menu(self):
        self.state["pending_selection"] = {"options": [1]}
        self.assertIn("72148", self.ask("lumbar MRI", self.state))
        self.assertIsNone(self.state["pending_selection"])
        self.ask("1", self.state)
        self.assertIn("CPT 72148", self.api.call_args.kwargs["instructions"])

    def test_label_keeps_payer(self):
        self.ask("How much is a colonoscopy with ConnectiCare?", self.state)
        self.ask("Diagnostic colonoscopy", self.state)
        args = self.api.call_args.kwargs
        self.assertIn("ConnectiCare", args["input"][0]["content"])
        self.assertIn("45378", args["instructions"])

    def test_switch_payer_mid_menu(self):
        self.ask("How much is a lumbar MRI with ConnectiCare?", self.state)
        self.ask("How much is a lumbar MRI with Molina?", self.state)
        self.ask("1", self.state)
        question = self.api.call_args.kwargs["input"][0]["content"]
        self.assertIn("Molina", question)
        self.assertNotIn("ConnectiCare", question)

    def test_payer_name_alone_stays_in_plan_flow(self):
        self.state["pending_selection"] = {"options": [1, 2]}
        self.ask("Connecticare", self.state)
        self.conv.resolve_plan_selection.assert_called_once_with("Connecticare", self.state)
        self.api.assert_not_called()

    def test_personal_before_menu(self):
        for q in ("How much will I personally pay for a lumbar MRI with ConnectiCare?",
                  "What is my out-of-pocket cost for CPT 72148?",
                  "How much would I owe for a screening mammogram?"):
            self.assertIn("deductible", self.ask(q, self.state))
            self.assertFalse(self.state.get("pending_procedure"))
            self.assertEqual(self.state["pricing_results"], [])
        self.api.assert_not_called()

    def test_named_site(self):
        for q in ("Compare self-pay prices for an MRI of the lumbar spine without contrast at Milford Hospital only.",
                  "What does a colonoscopy cost at Rockville General?",
                  "Can you price a lumbar MRI at Greenwich Hospital?"):
            self.assertIn("multiple locations", self.ask(q, self.state))
            self.assertFalse(self.state.get("pricing_results"))
        self.api.assert_not_called()

    def test_combined_limits_interrupt_plan(self):
        self.state.update(pending_selection=[1], billing_code="72148", payer_name="old")
        reply = self.ask("What will I pay at Milford Hospital?", self.state)
        self.assertIn("deductible", reply)
        self.assertIn("multiple locations", reply)
        self.assertIsNone(self.state["pending_selection"])
        self.assertIsNone(self.state["billing_code"])
        self.conv.resolve_plan_selection.assert_not_called()
        self.api.assert_not_called()

    def test_no_stale_menu(self):
        self.ask("How much is a lumbar MRI?", self.state)
        self.ask("Milford Hospital only", self.state)
        self.assertNotIn("pending_procedure", self.state)
        self.assertIn("45380", self.ask("How much is a colonoscopy?", self.state))

    def test_published_rate_still_allowed(self):
        for question in ("What are the self-pay prices for a lumbar MRI without contrast?",
                         "How much does a lumbar MRI without contrast cost with ConnectiCare?",
                         "Show prices for CPT 72148 across Connecticut hospitals"):
            self.assertEqual(self.ask(question, self.state), "done")

    def test_mri(self):
        answer = self.ask("How much does a lumbar MRI cost?", self.state)
        for code in ("72148", "72149", "72158"):
            self.assertIn(code, answer)
        self.api.assert_not_called()
        self.assertFalse(self.state["pricing_results"])
        self.ask("without contrast", self.state)
        self.assertIn("CPT 72148", self.api.call_args.kwargs["instructions"])

    def test_colon(self):
        self.assertIn("45380", self.ask("How much does a colonoscopy cost?", self.state))
        self.api.assert_not_called()
        self.ask("2", self.state)
        self.assertIn("45380", self.api.call_args.kwargs["instructions"])

    def test_invalid_cancel(self):
        self.ask("lumbar spine MRI", self.state)
        self.assertIn("72148", self.ask("99", self.state))
        self.ask("cancel", self.state)
        self.assertNotIn("pending_procedure", self.state)
        self.api.assert_not_called()

    def test_direct(self):
        for q in ("MRI lumbar spine without contrast", "CPT 72148", "screening mammogram",
                  "colonoscopy with biopsy", "lumbar MRI with contrast"):
            self.assertEqual(self.ask(q, self.state), "done")

    def test_plan(self):
        self.state["pending_selection"] = {"options": []}
        self.ask("Commercial", self.state)
        self.conv.resolve_plan_selection.assert_called_once_with("Commercial", self.state)
        self.api.assert_not_called()

    def test_insurance(self):
        self.ask("How much is a lumbar MRI with ConnectiCare?", self.state)
        self.ask("3", self.state)
        args = self.api.call_args.kwargs
        self.assertIn("ConnectiCare", args["input"][0]["content"])
        self.assertIn("72158", args["instructions"])

    def test_mismatch(self):
        self.ask("Price for lumbar MRI?", self.state)
        call = SimpleNamespace(type="function_call", name="compare_cash_prices",
                               arguments=json.dumps(dict(billing_code="72148")))
        self.api.return_value.output = [call]
        self.assertIn("did not match", self.ask("2", self.state))
        self.db.compare_cash_prices.assert_not_called()

    def test_screen(self):
        self.ask("colonoscopy cost", self.state)
        self.assertIn("G0121", self.ask("screening", self.state))
        self.api.assert_not_called()
        self.ask("G0121", self.state)
        self.assertIn("HCPCS G0121", self.api.call_args.kwargs["instructions"])


    def test_privacy_before_routing(self):
        from privacy import NOTICE
        self.state["pending_selection"] = [{"plan_name": "Commercial"}]
        self.state["pricing_results"] = ["previous"]
        self.assertEqual(self.ask("My member ID is TEST-ONLY", self.state), NOTICE)
        self.assertEqual(self.state["pricing_results"], [])
        self.assertEqual(self.state["pending_selection"][0]["plan_name"], "Commercial")
        self.api.assert_not_called()
        self.db.search_procedure.assert_not_called()

    def test_model_storage_disabled(self):
        self.ask("How much does a screening mammogram cost?", self.state)
        self.api.assert_called()
        for request in self.api.call_args_list:
            self.assertIs(request.kwargs["store"], False)


if __name__ == "__main__":
    unittest.main()
