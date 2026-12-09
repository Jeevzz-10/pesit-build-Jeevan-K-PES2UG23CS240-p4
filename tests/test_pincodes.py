import os
import tempfile
import unittest
from decimal import Decimal

from pincodes import load_pincodes


class RealCsvTest(unittest.TestCase):
    def setUp(self):
        with self.assertLogs("pincodes", level="WARNING") as logs:
            self.pincodes = load_pincodes()
        self.warnings = "\n".join(logs.output)

    def test_all_unique_pincodes_loaded(self):
        self.assertEqual(len(self.pincodes), 28)  # 29 rows, 411001 appears twice

    def test_normal_row(self):
        p = self.pincodes["560020"]
        self.assertEqual(p.city, "Bengaluru")
        self.assertTrue(p.serviceable)
        self.assertTrue(p.cod_allowed)
        self.assertEqual(p.max_cod, Decimal("5000"))

    def test_duplicate_rows_use_strictest_values(self):
        p = self.pincodes["411001"]  # rows: Y,Y,10000 and Y,N,0
        self.assertTrue(p.serviceable)
        self.assertFalse(p.cod_allowed)
        self.assertEqual(p.max_cod, Decimal("0"))
        self.assertIn("411001", self.warnings)

    def test_blank_max_cod_is_none(self):
        self.assertIsNone(self.pincodes["411045"].max_cod)


class MessyCsvTest(unittest.TestCase):
    def load(self, text):
        with tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="") as f:
            f.write("pincode,city,serviceable,cod_allowed,max_cod\n" + text)
        self.addCleanup(os.unlink, f.name)
        return load_pincodes(f.name)

    def test_spaces_and_lowercase_flags(self):
        p = self.load(" 560001 , Bengaluru , y , y , 500 \n")["560001"]
        self.assertTrue(p.serviceable and p.cod_allowed)
        self.assertEqual(p.max_cod, Decimal("500"))

    def test_unknown_flag_counts_as_no(self):
        self.assertFalse(self.load("560001,Bengaluru,Y,Yes,500\n")["560001"].cod_allowed)

    def test_bad_max_cod_is_none(self):
        for bad in ["abc", "-5", "nan"]:
            self.assertIsNone(self.load(f"560001,Bengaluru,Y,Y,{bad}\n")["560001"].max_cod, bad)

    def test_invalid_pincode_row_is_skipped(self):
        with self.assertLogs("pincodes", level="WARNING"):
            pincodes = self.load("12345,X,Y,Y,100\n056001,X,Y,Y,100\n560001,Bengaluru,Y,Y,100\n")
        self.assertEqual(list(pincodes), ["560001"])

    def test_short_row_does_not_crash(self):
        p = self.load("560001,Bengaluru,Y\n")["560001"]
        self.assertFalse(p.cod_allowed)
        self.assertIsNone(p.max_cod)


if __name__ == "__main__":
    unittest.main()
