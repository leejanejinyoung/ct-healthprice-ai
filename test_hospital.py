"""Offline integration tests with a temporary DuckDB fixture. No live requests."""
import os
import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import duckdb
import query_tools
from conversation import create_conversation_state


class HospitalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / "fixture.duckdb"
        path = patch.object(query_tools, "DB_PATH", db)
        path.start()
        self.addCleanup(path.stop)
        with duckdb.connect(str(db)) as c:
            c.execute("""CREATE TABLE vw_hospital_source AS
                SELECT * FROM (VALUES
                ('a','HARTFORD HOSPITAL','HARTFORD HOSPITAL','2026-04-01',NULL),
                ('b','Bridgeport Hospital','Bridgeport Hospital | Milford Hospital','2026-04-01',NULL),
                ('c','Greenwich Hospital','Greenwich Hospital','2026-04-01',NULL))
                t(source,hospital_name,hospital_location,reporting_date,source_url)""")
            c.execute("""CREATE TABLE procedure_pricing_fast AS
                SELECT *, 'CPT' AS billing_code_type,'fixture' AS description,
                'outpatient' AS setting, NULL AS billing_class, NULL AS modifiers,
                'STANDARD' AS cash_price_flag FROM (VALUES
                ('a','47562',101),('a','47563',102),('b','47562',201),
                ('c','47564',301)) t(source,billing_code,cash_price)""")
        with patch.dict('sys.modules', {'openai': MagicMock(), 'dotenv': MagicMock()}), patch.dict(os.environ,OPENAI_API_KEY='offline'):
            self.engine=runpy.run_path(str(Path(__file__).with_name('ai_engine.py')))
        self.api=self.engine['client'].responses.create
        self.state=create_conversation_state()

    def ask(self, question):
        answer=self.engine['ask_ai'](question,self.state)
        self.api.assert_not_called()
        return answer

    def start(self):
        reply=self.ask('how much does laparoscopic cholecystectomy at hartford hospital?')
        self.assertIn('47562',reply)
        self.assertIn('self-pay',reply)
        self.assertFalse(self.state['pricing_results'])

    def hartford_rows(self):
        with duckdb.connect(str(query_tools.DB_PATH)) as con:
            con.execute("DELETE FROM procedure_pricing_fast WHERE source='a'")
            con.execute("ALTER TABLE procedure_pricing_fast ALTER modifiers TYPE VARCHAR")
            for code, desc, prices in [
                ("47562","LAPAROSCOPIC CHOLECYSTECTOMY",[3550,3820]),
                ("47563","LAPARO CHOLECYSTECTOMY/GRAPH",[3860,4155]),
                ("47564","LAPARO CHOLECYSTECTOMY/EXPLR",[])]:
                for setting, price, mod in [("outpatient",None,None),("outpatient",None,"0.0")] + [
                        ("both",p,None) for p in prices]:
                    con.execute("INSERT INTO procedure_pricing_fast VALUES ('a',?,?,'CPT',?,?,NULL,?,?)",
                                [code,price,desc,setting,mod,"MISSING" if price is None else "STANDARD"])

    def test_both_for_standard(self):
        self.hartford_rows()
        self.start()
        self.ask("1")
        result=self.state["pricing_results"][0]
        self.assertEqual(result["data"].cash_price.tolist(),[3550,3820])
        self.assertEqual(set(result["data"].setting),{"both"})
        self.assertIn("outpatient",result["setting_note"])
        self.assertEqual(result["source_file_count"],1)

    def test_both_for_cholangiography(self):
        self.hartford_rows()
        self.start()
        self.ask("2")
        result=self.state["pricing_results"][0]
        self.assertEqual((result["minimum_price"],result["maximum_price"]),(3860,4155))

    def test_missing_cash(self):
        self.hartford_rows()
        self.start()
        self.assertIn("without a published cash price",self.ask("3"))
        self.assertFalse(self.state["pricing_results"])

    def test_setting_isolation(self):
        self.hartford_rows()
        with duckdb.connect(str(query_tools.DB_PATH)) as con:
            con.execute("INSERT INTO procedure_pricing_fast VALUES ('a','47562',999,'CPT','test','inpatient',NULL,NULL,'STANDARD')")
        self.ask("Outpatient CPT 47562 at Hartford Hospital")
        self.assertEqual(self.state["pricing_results"][0]["minimum_price"],3550)
        self.ask("Inpatient CPT 47562 at Hartford Hospital")
        self.assertEqual(self.state["pricing_results"][0]["minimum_price"],999)

    def test_hartford(self):
        self.start()
        self.ask('1')
        result=self.state['pricing_results'][0]
        self.assertEqual(result['data'].source.tolist(),['a'])
        self.assertEqual(result['minimum_price'],101)

    def test_other_variant(self):
        self.start()
        self.ask('With cholangiography')
        self.assertEqual(self.state['billing_code'],'47563')

    def test_no_statewide_fallback(self):
        self.start()
        self.assertIn('No published',self.ask('3'))
        self.assertFalse(self.state['pricing_results'])

    def test_shared(self):
        for name in ['Milford Hospital','Bridgeport Hospital','Unknown Hospital']:
            self.assertIn('multiple locations',self.ask('CPT 47562 at '+name))
            self.assertFalse(self.state['pricing_results'])

    def test_personal(self):
        self.assertIn('deductible',self.ask('What will I personally pay at Hartford Hospital?'))

    def test_cancel(self):
        self.start()
        self.ask('cancel')
        self.assertFalse(self.state.get('pending_procedure'))

    def test_direct(self):
        self.ask('CPT 47562 at Hartford Hospital')
        self.assertEqual(self.state['billing_code'],'47562')


if __name__=='__main__':
    unittest.main()
