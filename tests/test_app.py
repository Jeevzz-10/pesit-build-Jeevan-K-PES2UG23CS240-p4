import json
import logging
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

import app
from pincodes import load_pincodes


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        logging.disable(logging.WARNING)
        app.Handler.pincodes = load_pincodes()
        logging.disable(logging.NOTSET)
        app.Handler.log_message = lambda *args: None  # keep test output clean
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def get(self, path):
        try:
            with urlopen(self.base_url + path) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_yes(self):
        status, body = self.get("/serviceability?pincode=560020&cod_amount=1200")
        self.assertEqual(status, 200)
        self.assertTrue(body["serviceable"])
        self.assertTrue(body["cod_allowed"])

    def test_no_is_200_with_reason(self):
        status, body = self.get("/serviceability?pincode=560020&cod_amount=9000")
        self.assertEqual(status, 200)
        self.assertFalse(body["cod_allowed"])
        self.assertIn("5000", body["reason"])

    def test_trailing_slash(self):
        self.assertEqual(self.get("/serviceability/?pincode=560020")[0], 200)

    def test_bad_input_is_400(self):
        for query in ["", "?pincode=abc", "?pincode=560020&cod_amount=-1", "?pincode=560020&pincode=560014"]:
            with self.subTest(query=query):
                status, body = self.get("/serviceability" + query)
                self.assertEqual(status, 400)
                self.assertIn("error", body)

    def test_unknown_path_is_404(self):
        status, body = self.get("/")
        self.assertEqual(status, 404)
        self.assertIn("/serviceability", body["error"])


if __name__ == "__main__":
    unittest.main()
