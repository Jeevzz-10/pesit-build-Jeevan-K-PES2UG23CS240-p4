"""HTTP API.  Run: python app.py   Open: http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200"""

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from pincodes import load_pincodes
from serviceability import InvalidInput, check

EXAMPLE = "/serviceability?pincode=560020&cod_amount=1200"


class Handler(BaseHTTPRequestHandler):
    pincodes = {}

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.rstrip("/") != "/serviceability":
            return self.send_json(404, {"error": f"Not found. Try {EXAMPLE}"})

        params = parse_qs(url.query)
        try:
            result = check(self.pincodes, one_value(params, "pincode"), one_value(params, "cod_amount"))
        except InvalidInput as e:
            return self.send_json(400, {"error": str(e)})
        self.send_json(200, result)

    def send_json(self, status, body):
        data = json.dumps(body, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def one_value(params, name):
    values = params.get(name, [])
    if len(values) > 1:
        raise InvalidInput(f"{name} was given more than once")
    return values[0] if values else None


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    Handler.pincodes = load_pincodes()
    port = int(os.environ.get("PORT", "8000"))
    print(f"Loaded {len(Handler.pincodes)} pincodes. Open http://127.0.0.1:{port}{EXAMPLE}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
