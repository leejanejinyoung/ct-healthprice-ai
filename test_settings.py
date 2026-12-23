"""Temporary data only. No API key required."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import duckdb
import query_tools as q
import conversation as c


class Coverage(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = Path(tmp.name) / 'test.duckdb'
        path = patch.object(q, "DB_PATH", db)
        path.start()
        self.addCleanup(path.stop)
        with duckdb.connect(str(db)) as con:
            con.execute("""CREATE TABLE vw_hospital_source AS SELECT source, source hospital_name,
             source hospital_location, '2026-04-01' reporting_date, NULL source_url
             FROM (VALUES ('A'),('B'),('C')) t(source)""")
            con.execute("""CREATE TABLE procedure_pricing_fast AS SELECT *,
            'CPT' billing_code_type, '72148' billing_code, 'MRI' description,
            'facility' billing_class, NULL modifiers, 'STANDARD' cash_price_flag,
            'PAYER' payer_normalized,'Payer' payer_name, 'PLAN' plan_normalized,
            'Plan' plan_name, 500 gross_charge, NULL negotiated_percentage,
            CAST(NULL AS VARCHAR) negotiated_algorithm,'fee schedule' methodology,
            NULL median_amount, NULL percentile_10, NULL percentile_90, 0 allowed_amount_count,
            NULL additional_generic_notes,NULL additional_payer_notes,NULL footnote
            FROM (VALUES ('A','outpatient',100,70), ('A','both',100,70),
                ('B','both',200,90),('B','both',200,90),('B','both',250,95),
                ('C','inpatient',300,80)) t(source,setting,cash_price,negotiated_dollar)""")

    def test_cash(self):
        d=q.compare_cash_prices('72148')
        self.assertEqual(len(d),4)
        self.assertEqual(d.source.nunique(),2)
        self.assertEqual(set(d.setting),{'both','outpatient'})
        self.assertEqual(q.summarize_cash_prices(d)['maximum_price'],250)
    def test_shared_only(self):
        self.assertEqual(len(q.compare_cash_prices('72148',setting='both')),3)
    def test_inpatient(self):
        self.assertEqual(set(q.compare_cash_prices('72148',setting='inpatient').setting),{'both','inpatient'})
    def test_search(self):
        d=q.search_insurance_plans('payer','72148')
        self.assertEqual(len(d),1)
        self.assertEqual(d.iloc[0].files_with_dollar_rates,2)
    def test_selection(self):
        state=c.create_conversation_state()
        d=q.search_insurance_plans('payer','72148',setting='inpatient')
        c.handle_plan_search(d,dict(billing_code='72148',billing_code_type='CPT',setting='inpatient'),state)
        answer=c.resolve_plan_selection('1',state)
        self.assertTrue(state['pricing_results'],answer)
        self.assertEqual(set(state['pricing_results'][0]['data'].setting),{'both','inpatient'})
    def test_negotiated(self):
        d=q.compare_negotiated_rates('72148','PAYER','PLAN')
        self.assertEqual(set(d.source),{'A','B'})
        self.assertEqual(set(d.negotiated_dollar),{70,90,95})
    def test_no_match(self):
        self.assertTrue(q.compare_cash_prices('00000').empty)
    def test_invalid(self):
        with self.assertRaises(ValueError):
            q.compare_cash_prices('72148',setting='other')
