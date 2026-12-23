"""Check the public demo against the pilot's medication renderer."""
from pathlib import Path
import unittest

from streamlit.testing.v1 import AppTest


class Demo(unittest.TestCase):
    def test_plan_changes(self):
        app = AppTest.from_file(str(Path(__file__).with_name("demo.py"))).run()
        self.assertFalse(app.exception)
        self.assertIn("Original dollar field for review", [x.label for x in app.expander])
        for index, values in enumerate([
            ["$8.00", "$6.25", "$5.50"], ["$8.00", "72%"],
            ["$8.00", "55%"], ["$8.00"], ["$8.00", "$4.80"]
        ]):
            app.selectbox[0].select_index(index).run()
            self.assertFalse(app.exception)
            self.assertEqual([m.value for m in app.metric], values)
