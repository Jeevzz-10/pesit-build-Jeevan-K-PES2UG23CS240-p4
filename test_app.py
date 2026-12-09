"""Tests: python -m unittest -v"""

import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import app


def write_csv(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="")
    f.write(text)
    f.close()
    return f.name


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.records, self.warnings = app.load_pincodes()

    def test_loads_repo_csv(self):
        self.assertEqual(len(self.records), 28)   # 29 data rows, 411001 appears twice

    def test_duplicate_pincode_merged_strictly(self):
        rec = self.records["411001"]
        self.assertTrue(rec["serviceable"])
        self.assertFalse(rec["cod_allowed"])      # one of the two rows says N
        self.assertTrue(rec["conflicting_rows"])
        self.assertTrue(any("411001" in w for w in self.warnings))

    def test_blank_max_cod_is_none(self):
        self.assertIsNone(self.records["411045"]["max_cod"])

    def test_messy_rows(self):
        path = write_csv("pincode,city,serviceable,cod_allowed,max_cod\r\n"
                         " 560001 , Bengaluru , y , Yes , abc\r\n"
                         "12345,X,Y,Y,100\r\n")
        try:
            records, warnings = app.load_pincodes(path)
        finally:
            os.unlink(path)
        self.assertEqual(list(records), ["560001"])
        rec = records["560001"]
        self.assertTrue(rec["serviceable"])        # lower-case y accepted
        self.assertFalse(rec["cod_allowed"])       # "Yes" is not Y/N -> safe default N
        self.assertIsNone(rec["max_cod"])
        self.assertEqual(len(warnings), 3)


class ReloadTests(unittest.TestCase):
    HEADER = "pincode,city,serviceable,cod_allowed,max_cod\r\n"

    def setUp(self):
        self.path = write_csv(self.HEADER + "560001,Bengaluru,N,N,0\r\n")
        self.store = app.PincodeStore(self.path)

    def tearDown(self):
        if os.path.exists(self.path):
            os.unlink(self.path)

    def rewrite(self, text, mtime):
        with open(self.path, "w", newline="") as f:
            f.write(text)
        os.utime(self.path, (mtime, mtime))         # force a different mtime, even on fast writes

    def test_reloads_when_csv_changes(self):
        self.assertFalse(self.store.records["560001"]["serviceable"])
        self.rewrite(self.HEADER + "560001,Bengaluru,Y,Y,500\r\n", 1_000_000)
        self.store.refresh()
        self.assertTrue(self.store.records["560001"]["serviceable"])

    def test_keeps_last_good_data_when_file_disappears(self):
        os.unlink(self.path)
        self.store.refresh()
        self.assertIn("560001", self.store.records)

    def test_keeps_last_good_data_when_reload_fails(self):
        with open(self.path, "wb") as f:
            f.write(bytes([0xFF, 0xFE, 0x00]) + b" not utf-8")
        os.utime(self.path, (2_000_000, 2_000_000))
        self.store.refresh()
        self.assertIn("560001", self.store.records)


class DecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, _ = app.load_pincodes()

    def check(self, pin, amount):
        return app.check_serviceability(self.records, pin, app.parse_cod_amount(amount))

    def test_cod_allowed_within_limit(self):
        r = self.check("560020", "1200")
        self.assertTrue(r["serviceable"])
        self.assertTrue(r["cod_allowed"])
        self.assertIsNone(r["reason"])
        self.assertEqual(r["max_cod_amount"], 5000)

    def test_limit_is_inclusive(self):
        self.assertTrue(self.check("560020", "5000")["cod_allowed"])
        r = self.check("560020", "5000.01")
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "COD_LIMIT_EXCEEDED")

    def test_cod_not_available(self):
        r = self.check("560014", "100")
        self.assertTrue(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "COD_NOT_AVAILABLE")
        self.assertIsNone(r["max_cod_amount"])

    def test_not_serviceable_beats_cod_yes(self):
        # 560023 says serviceable=N but cod_allowed=Y: no delivery means no COD.
        r = self.check("560023", "100")
        self.assertFalse(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertEqual(r["reason_code"], "NOT_SERVICEABLE")

    def test_unknown_pincode(self):
        r = self.check("560034", "1200")           # the example pincode in the brief is NOT in the CSV
        self.assertFalse(r["serviceable"])
        self.assertEqual(r["reason_code"], "PINCODE_NOT_FOUND")

    def test_blank_limit_means_no_cod(self):
        self.assertEqual(self.check("411045", "100")["reason_code"], "COD_LIMIT_NOT_CONFIGURED")

    def test_conflicting_duplicate(self):
        r = self.check("411001", "100")
        self.assertTrue(r["serviceable"])
        self.assertFalse(r["cod_allowed"])
        self.assertIn("data_warning", r)

    def test_no_amount_is_prepaid_check(self):
        r = self.check("560020", None)
        self.assertTrue(r["serviceable"])
        self.assertIsNone(r["cod_allowed"])
        self.assertIsNone(r["reason"])


class ValidationTests(unittest.TestCase):
    def test_bad_pincodes(self):
        for bad in [None, "", "56002", "5600200", "060020", "56OO20", "560 20", "-56002"]:
            with self.assertRaises(app.BadRequest, msg=bad):
                app.parse_pincode(bad)

    def test_pincode_trimmed(self):
        self.assertEqual(app.parse_pincode(" 560020 "), "560020")

    def test_bad_amounts(self):
        for bad in ["-5", "0", "0.00", "abc", "1e5", "nan", "inf", "1,200", "12.345"]:
            with self.assertRaises(app.BadRequest, msg=bad):
                app.parse_cod_amount(bad)

    def test_good_amounts(self):
        self.assertEqual(str(app.parse_cod_amount("1200")), "1200")
        self.assertEqual(str(app.parse_cod_amount("1200.5")), "1200.5")
        self.assertIsNone(app.parse_cod_amount(""))


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.Handler.store = app.PincodeStore()
        app.Handler.log_message = lambda *a: None
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path) as resp:
                return resp.status, resp.headers["Content-Type"], json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], json.loads(e.read())

    def test_ok(self):
        status, ctype, body = self.get("/serviceability?pincode=560020&cod_amount=1200")
        self.assertEqual(status, 200)
        self.assertTrue(ctype.startswith("application/json"))
        self.assertTrue(body["serviceable"] and body["cod_allowed"])

    def test_no_is_still_200_with_reason(self):
        status, _, body = self.get("/serviceability?pincode=560056&cod_amount=1200")
        self.assertEqual(status, 200)
        self.assertFalse(body["serviceable"])
        self.assertTrue(body["reason"])

    def test_bad_input_is_400(self):
        for q in ["", "?pincode=abc", "?pincode=560020&cod_amount=-1", "?pincode=560020&pincode=560014"]:
            status, _, body = self.get("/serviceability" + q)
            self.assertEqual(status, 400, q)
            self.assertIn("error", body)

    def test_trailing_slash_and_index(self):
        self.assertEqual(self.get("/serviceability/?pincode=560020")[0], 200)
        self.assertEqual(self.get("/")[0], 200)
        self.assertEqual(self.get("/health")[2]["status"], "ok")

    def test_unknown_path_404(self):
        self.assertEqual(self.get("/nope")[0], 404)


if __name__ == "__main__":
    unittest.main()
