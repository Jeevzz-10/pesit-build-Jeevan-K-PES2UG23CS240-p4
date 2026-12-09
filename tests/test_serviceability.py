import logging
import unittest

from pincodes import load_pincodes
from serviceability import InvalidInput, check, parse_cod_amount, parse_pincode

logging.disable(logging.WARNING)  # the duplicate-row warning is tested in test_pincodes
PINCODES = load_pincodes()
logging.disable(logging.NOTSET)


def ask(pincode, cod_amount=None):
    return check(PINCODES, pincode, cod_amount)


class DeliveryTest(unittest.TestCase):
    def test_serviceable_with_cod_within_limit(self):
        r = ask("560020", "1200")
        self.assertEqual(r["city"], "Bengaluru")
        self.assertTrue(r["serviceable"])
        self.assertTrue(r["cod_allowed"])
        self.assertEqual(r["max_cod_amount"], 5000)
        self.assertIsNone(r["reason"])

    def test_pincode_not_in_csv(self):
        r = ask("560034", "1200")  # the example pincode in the brief
        self.assertFalse(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "PINCODE_NOT_FOUND")

    def test_not_serviceable(self):
        r = ask("560056", "1200")
        self.assertFalse(r["serviceable"])
        self.assertEqual(r["reason_code"], "NOT_SERVICEABLE")

    def test_no_delivery_means_no_cod_even_if_csv_says_cod_y(self):
        r = ask("560023", "100")  # serviceable=N, cod_allowed=Y
        self.assertFalse(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertIsNone(r["max_cod_amount"])
        self.assertEqual(r["reason_code"], "NOT_SERVICEABLE")

    def test_without_amount_only_delivery_is_checked(self):
        r = ask("560020")
        self.assertTrue(r["serviceable"])
        self.assertIsNone(r["cod_allowed"])
        self.assertIsNone(r["reason"])


class CodTest(unittest.TestCase):
    def test_limit_is_inclusive(self):
        self.assertTrue(ask("560020", "5000")["cod_allowed"])
        r = ask("560020", "5000.01")
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "COD_LIMIT_EXCEEDED")
        self.assertEqual(r["cod_amount"], 5000.01)

    def test_cod_not_available(self):
        r = ask("560014", "100")
        self.assertTrue(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertIsNone(r["max_cod_amount"])
        self.assertEqual(r["reason_code"], "COD_NOT_AVAILABLE")

    def test_blank_limit_means_no_cod(self):
        r = ask("411045", "100")  # cod_allowed=Y but max_cod is blank
        self.assertTrue(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "COD_LIMIT_NOT_SET")

    def test_conflicting_duplicate_refuses_cod(self):
        r = ask("411001", "100")
        self.assertTrue(r["serviceable"])
        self.assertFalse(r["cod_allowed"])


class InputTest(unittest.TestCase):
    def test_valid_pincode_is_trimmed(self):
        self.assertEqual(parse_pincode(" 560020 "), "560020")

    def test_invalid_pincodes(self):
        for bad in [None, "", "56002", "5600201", "060020", "56OO20", "-56002", "5600.2"]:
            with self.subTest(bad=bad), self.assertRaises(InvalidInput):
                parse_pincode(bad)

    def test_valid_amounts(self):
        self.assertEqual(str(parse_cod_amount("1200")), "1200")
        self.assertEqual(str(parse_cod_amount(" 1200.50 ")), "1200.50")
        self.assertIsNone(parse_cod_amount(None))
        self.assertIsNone(parse_cod_amount(" "))

    def test_invalid_amounts(self):
        for bad in ["0", "0.00", "-5", "abc", "1e5", "nan", "inf", "1,200", "12.345", "Rs100"]:
            with self.subTest(bad=bad), self.assertRaises(InvalidInput):
                parse_cod_amount(bad)


if __name__ == "__main__":
    unittest.main()
