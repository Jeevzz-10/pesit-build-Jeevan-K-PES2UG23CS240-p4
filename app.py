"""P4 - Pincode serviceability API.

Run:   python3 app.py      (Windows: python app.py)
Open:  http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200

Uses only the Python standard library, so there is nothing to install.
The CSV is read from the same folder as this file (override with PINCODES_CSV).
"""

import csv
import json
import os
import re
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_CSV = BASE_DIR / "p4_pincodes.csv"

PINCODE_RE = re.compile(r"^[1-9][0-9]{5}$")          # Indian pincodes never start with 0
AMOUNT_RE = re.compile(r"^[0-9]+(\.[0-9]{1,2})?$")    # rupees, up to 2 decimals (paise)
YES, NO = "Y", "N"


# --------------------------------------------------------------------------- data

def _flag(value, field, line_no, warnings):
    v = (value or "").strip().upper()
    if v in (YES, NO):
        return v == YES
    # Unknown flag -> treat as "no" (the safe answer for a delivery/COD check).
    warnings.append(f"line {line_no}: {field}={value!r} is not Y/N, treated as N")
    return False


def _max_cod(value, line_no, warnings):
    v = (value or "").strip()
    if v == "":
        return None                               # limit not configured
    if not AMOUNT_RE.match(v):
        warnings.append(f"line {line_no}: max_cod={value!r} is not a number, treated as not configured")
        return None
    return Decimal(v)


def load_pincodes(csv_path=DEFAULT_CSV):
    """Read the CSV into {pincode: record}. Returns (records, warnings).

    Duplicate pincodes with different values are merged conservatively:
    serviceable / COD only if *every* row says Y, and the lowest COD limit wins.
    """
    rows_by_pin = {}
    warnings = []
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        # header is line 1, so the first data row is line 2
        for line_no, raw in enumerate(reader, start=2):
            row = {(k or "").strip().lower(): (v or "") for k, v in raw.items()}
            pin = row.get("pincode", "").strip()
            if not PINCODE_RE.match(pin):
                warnings.append(f"line {line_no}: invalid pincode {pin!r}, row skipped")
                continue
            rows_by_pin.setdefault(pin, []).append({
                "line": line_no,
                "city": row.get("city", "").strip() or None,
                "serviceable": _flag(row.get("serviceable"), "serviceable", line_no, warnings),
                "cod_allowed": _flag(row.get("cod_allowed"), "cod_allowed", line_no, warnings),
                "max_cod": _max_cod(row.get("max_cod"), line_no, warnings),
            })

    records = {}
    for pin, rows in rows_by_pin.items():
        limits = [r["max_cod"] for r in rows]
        record = {
            "pincode": pin,
            "city": rows[0]["city"],
            "serviceable": all(r["serviceable"] for r in rows),
            "cod_allowed": all(r["cod_allowed"] for r in rows),
            "max_cod": None if any(m is None for m in limits) else min(limits),
            "conflicting_rows": False,
        }
        if len(rows) > 1:
            distinct = {(r["serviceable"], r["cod_allowed"], r["max_cod"]) for r in rows}
            if len(distinct) > 1:
                record["conflicting_rows"] = True
                warnings.append(
                    f"pincode {pin}: {len(rows)} rows disagree (lines "
                    f"{', '.join(str(r['line']) for r in rows)}), merged using the strictest values"
                )
        records[pin] = record
    return records, warnings


class PincodeStore:
    """Holds the loaded data and reloads it when the CSV file changes on disk.

    If a reload fails (file half-written, deleted, bad encoding) the last good
    data keeps being served, so a bad edit never takes the API down.
    """

    def __init__(self, csv_path=DEFAULT_CSV):
        self.csv_path = Path(csv_path)
        self._lock = threading.Lock()
        self._mtime = self.csv_path.stat().st_mtime_ns
        self.records, self.warnings = load_pincodes(self.csv_path)   # fail fast at startup

    def refresh(self):
        try:
            mtime = self.csv_path.stat().st_mtime_ns
        except OSError as e:
            print(f"DATA WARNING: cannot read {self.csv_path.name} ({e}); serving last good data")
            return
        if mtime == self._mtime:
            return
        with self._lock:
            if mtime == self._mtime:                 # another request already reloaded it
                return
            self._mtime = mtime
            try:
                records, warnings = load_pincodes(self.csv_path)
            except Exception as e:                   # keep the old data on any load error
                print(f"DATA WARNING: reload of {self.csv_path.name} failed ({e}); serving last good data")
                return
            self.records, self.warnings = records, warnings
            print(f"Reloaded {len(records)} pincodes from {self.csv_path.name}")
            for w in warnings:
                print("DATA WARNING:", w)


# --------------------------------------------------------------------------- logic

class BadRequest(ValueError):
    pass


def parse_pincode(value):
    if value is None:
        raise BadRequest("pincode is required, e.g. ?pincode=560020")
    pin = value.strip()
    if not PINCODE_RE.match(pin):
        raise BadRequest("pincode must be exactly 6 digits and cannot start with 0")
    return pin


def parse_cod_amount(value):
    if value is None or value.strip() == "":
        return None                               # no COD amount -> prepaid order, COD not checked
    v = value.strip()
    if not AMOUNT_RE.match(v):
        raise BadRequest("cod_amount must be a positive number in rupees with at most 2 decimals, e.g. 1200 or 1200.50")
    amount = Decimal(v)
    if amount <= 0:
        raise BadRequest("cod_amount must be greater than 0 (leave it out for prepaid orders)")
    return amount


def _num(d):
    """Decimal -> int if whole, else float, for clean JSON."""
    if d is None:
        return None
    return int(d) if d == d.to_integral_value() else float(d)


def check_serviceability(records, pincode, cod_amount):
    """Core decision. pincode/cod_amount must already be validated."""
    rec = records.get(pincode)
    result = {
        "pincode": pincode,
        "city": rec["city"] if rec else None,
        "serviceable": False,
        "cod_amount": _num(cod_amount),
        "cod_allowed": False if cod_amount is not None else None,
        "max_cod_amount": None,
        "reason_code": None,
        "reason": None,
    }

    if rec is None:
        result.update(reason_code="PINCODE_NOT_FOUND",
                      reason=f"We do not deliver to {pincode}: it is not in our serviceable pincode list.")
        return result

    if rec["conflicting_rows"]:
        result["data_warning"] = "This pincode has conflicting rows in the data; the strictest values were used."

    if not rec["serviceable"]:
        result.update(reason_code="NOT_SERVICEABLE",
                      reason=f"We do not deliver to {pincode} ({rec['city']}) at the moment.")
        return result

    result["serviceable"] = True
    cod_offered = rec["cod_allowed"] and rec["max_cod"] is not None and rec["max_cod"] > 0
    result["max_cod_amount"] = _num(rec["max_cod"]) if cod_offered else None

    if cod_amount is None:
        # Prepaid order / serviceability-only check: nothing to refuse.
        result["note"] = "cod_amount not given, so COD was not checked."
        return result

    if not rec["cod_allowed"]:
        result.update(reason_code="COD_NOT_AVAILABLE",
                      reason=f"Cash on delivery is not available for {pincode}. Use prepaid payment.")
    elif rec["max_cod"] is None or rec["max_cod"] <= 0:
        result.update(reason_code="COD_LIMIT_NOT_CONFIGURED",
                      reason=f"Cash on delivery is not available for {pincode}: no COD limit is set for it.")
    elif cod_amount > rec["max_cod"]:
        result.update(reason_code="COD_LIMIT_EXCEEDED",
                      reason=f"COD amount Rs {_num(cod_amount)} is above the Rs {_num(rec['max_cod'])} "
                             f"COD limit for {pincode}. Use prepaid payment or a smaller amount.")
    else:
        result["cod_allowed"] = True
    return result


# --------------------------------------------------------------------------- http

class Handler(BaseHTTPRequestHandler):
    store = None            # PincodeStore, set in main()

    def _send(self, status, payload):
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        params = parse_qs(url.query, keep_blank_values=True)
        path = url.path.rstrip("/") or "/"
        self.store.refresh()                         # pick up CSV edits without a restart
        records, data_warnings = self.store.records, self.store.warnings

        if path == "/":
            host = self.headers.get("Host", "127.0.0.1:8000")
            return self._send(200, {
                "service": "Pincode serviceability API",
                "usage": "GET /serviceability?pincode=<6 digits>&cod_amount=<rupees, optional>",
                "examples": [
                    f"http://{host}/serviceability?pincode=560020&cod_amount=1200",
                    f"http://{host}/serviceability?pincode=560020&cod_amount=9000",
                    f"http://{host}/serviceability?pincode=560014&cod_amount=1200",
                    f"http://{host}/serviceability?pincode=560056&cod_amount=1200",
                    f"http://{host}/serviceability?pincode=560034&cod_amount=1200",
                ],
                "pincodes_loaded": len(records),
                "data_warnings": data_warnings,
            })

        if path == "/health":
            return self._send(200, {"status": "ok", "pincodes_loaded": len(records)})

        if path != "/serviceability":
            return self._send(404, {"error": f"Unknown path {url.path}. Try /serviceability?pincode=560020&cod_amount=1200"})

        try:
            for name in ("pincode", "cod_amount"):
                if len(params.get(name, [])) > 1:
                    raise BadRequest(f"{name} was given more than once")
            pincode = parse_pincode(params.get("pincode", [None])[0])
            cod_amount = parse_cod_amount(params.get("cod_amount", [None])[0])
        except BadRequest as e:
            return self._send(400, {"error": str(e)})

        return self._send(200, check_serviceability(records, pincode, cod_amount))

    def log_message(self, fmt, *args):  # shorter console log
        print(f"{self.address_string()} - {fmt % args}")


def main():
    csv_path = Path(os.environ.get("PINCODES_CSV", DEFAULT_CSV))
    store = PincodeStore(csv_path)
    Handler.store = store
    for w in store.warnings:
        print("DATA WARNING:", w)

    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    print(f"Loaded {len(store.records)} pincodes from {csv_path.name}")
    print(f"Try: http://127.0.0.1:{port}/serviceability?pincode=560020&cod_amount=1200")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


if __name__ == "__main__":
    main()
