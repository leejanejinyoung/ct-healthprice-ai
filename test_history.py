"""Streamlit UI tests with synthetic prices and no network or API calls."""
from pathlib import Path
import sys
from types import ModuleType
import unittest
from unittest.mock import patch
import pandas as pd
from streamlit.testing.v1 import AppTest
from conversation import capture_pricing_result

class History(unittest.TestCase):
    def setUp(self):
        self.calls = []
        engine = ModuleType("ai_engine")
        engine.ask_ai = self.ask
        engine._OPTIONS = {"mri": [("Without contrast", "72148", None)]}
        stub = patch.dict(sys.modules, {"ai_engine": engine})
        stub.start()
        self.addCleanup(stub.stop)
        # Redirect performance output to a temporary directory instead.
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        source = Path(__file__).with_name("app.py").read_text(encoding="utf-8")
        self.script = Path(tmp.name) / "app.py"
        self.script.write_text(source, encoding="utf-8")
        self.a = self.session()

    def session(self):
        return AppTest.from_file(str(self.script), default_timeout=15).run()

    def ask(self, prompt, ctx):
        self.calls.append(prompt)
        ctx["pricing_results"] = []
        if prompt == "Insurance":
            ctx.update(billing_code="72148", pending_selection=[
                dict(payer_name="ConnectiCare", plan_name="Commercial")])
            return "I found the following payer-plan combinations:"
        if prompt == "MRI":
            ctx.update(pending_procedure=dict(kind="mri"))
            return "Which lumbar MRI?"
        if prompt == "1":
            if ctx.get("pending_selection"):
                ctx.update(pending_selection=None, plan_name="Commercial")
                return "Commercial selected"
            ctx.update(pending_procedure=None)
            return "MRI selected"
        ctx.update(billing_code="47562")
        df = pd.DataFrame([dict(hospital_name="Hartford Hospital", source="test.csv",
            setting="both", billing_code="47562", billing_class=None, modifiers=None,
            cash_price=v, cash_price_flag="STANDARD", reporting_date="2026-04-01",
            description="Test") for v in (3550.,3820.)])
        capture_pricing_result(ctx, df, "cash")
        return "Cash"

    def send(self, prompt):
        self.a.chat_input[0].set_value(prompt).run()
        self.assertFalse(self.a.exception)

    def click(self, key=None):
        button = self.a.button(key=key) if key else self.a.sidebar.button[0]
        button.click().run()
        self.assertFalse(self.a.exception)

    def test_resume(self):
        self.a.radio[0].set_value("Detailed").run()
        self.send("Insurance")
        self.click()
        self.send("Hartford")
        self.assertTrue(self.a.get("arrow_vega_lite_chart"))
        self.click("thread_1")
        self.assertFalse(self.a.dataframe)
        self.click("pick_1_1_1")
        self.assertEqual(self.a.session_state["chats"][1]["context"]["plan_name"],"Commercial")
        self.click("thread_2")
        self.assertTrue(self.a.get("arrow_vega_lite_chart"))
        self.assertEqual(self.a.dataframe[1].value["cash_price"].tolist(),[3550.,3820.])
        self.assertIsNone(self.a.session_state["chats"][2]["context"]["plan_name"])
        self.assertEqual(self.calls,["Insurance","Hartford","1"])

    def test_empty_delete_isolation(self):
        self.click()
        self.click()
        self.assertFalse(self.a.session_state["chats"])
        self.send("Insurance")
        self.assertFalse(self.session().session_state["chats"])
        self.click()
        self.send("Insurance")
        self.click("delete_2")
        self.assertEqual(list(self.a.session_state["chats"]),[1])
        self.click("thread_1")
        self.assertIn("Commercial",self.a.button(key="pick_1_1_1").label)

    def test_procedure(self):
        self.send("MRI")
        self.click()
        self.send("Insurance")
        self.click("thread_1")
        self.click("pick_1_1_1")
        self.assertEqual(list(self.a.session_state["chats"]),[2,1])
        self.assertEqual(self.a.session_state["chats"][1]["messages"][-1]["content"],"MRI selected")
        self.click("thread_2")
        self.assertIn("Commercial",self.a.button(key="pick_2_1_1").label)

    def test_view(self):
        self.send("Hartford")
        self.assertFalse(self.a.dataframe)
        rendered=" ".join(m.value for m in self.a.markdown)
        self.assertIn("$3,550.00",rendered)
        self.assertIn("Billing type not reported",rendered)
        self.assertIn("test.csv",rendered)
        self.a.toggle[0].set_value(True).run()
        self.a.radio[0].set_value("Detailed").run()
        self.assertTrue(self.a.dataframe)
        self.a.radio[0].set_value("Simple").run()
        self.assertFalse(self.a.exception)
        self.assertEqual(self.calls,["Hartford"])

    def test_insurance_card(self):
        import pricing_ui
        df=pd.DataFrame([dict(Record="001",billing_code="72148",hospital_name="A <B>",billing_class="facility",
            negotiated_price_flag="STANDARD", pricing_type="MIXED_METHOD", negotiated_dollar=97.51,
            median_amount=288.97, cash_price=1437,allowed_amount_count=0,source="demo.csv")])
        with patch.object(pricing_ui,"st") as ui:
            pricing_ui.simple_prices(df,dict(kind="negotiated",record_count=1,source_file_count=1))
            card=ui.markdown.call_args.args[0]
            for text in ("$97.51","$288.97","Additional pricing rules","&lt;B&gt;","<dd>0</dd>"):
                self.assertIn(text,card)

    def test_shared(self):
        import pricing_ui
        df=pd.DataFrame([dict(Record="002",hospital_name="Bridgeport Hospital",billing_class=None,
            cash_price_flag="STANDARD", cash_price=802.78, billing_code="72148",source="test.csv",
            hospital_location="Bridgeport Hospital | Milford Hospital")])
        with patch.object(pricing_ui,"st") as ui:
            pricing_ui.simple_prices(df,dict(kind="cash",record_count=1,source_file_count=1))
            card=ui.markdown.call_args.args[0]
            self.assertIn("Milford Hospital",card.split("<details>")[0])
            self.assertNotIn("Source address",card)

    def test_private_input_stays_out_of_chat(self):
        from privacy import NOTICE
        self.send("MRI")
        self.send("My member ID is TEST-ONLY")
        self.assertEqual(self.calls, ["MRI"])
        self.assertIn(NOTICE, [w.value for w in self.a.warning])
        self.assertNotIn("TEST-ONLY", str(self.a.session_state["chats"]))
        self.send("1")
        self.assertEqual(self.calls, ["MRI", "1"])
