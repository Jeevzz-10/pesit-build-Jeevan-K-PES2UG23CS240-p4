# P4 – Pincode serviceability API

Checks whether we deliver to a pincode, and whether cash on delivery (COD) is allowed for an order amount.

```
python app.py
```

Open http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200

It needs only Python 3.7 or later, with nothing to install. Run the tests with `python -m unittest -v`. See [SUBMIT.md](SUBMIT.md) for the assumptions.

## Files

| File | What it does |
|---|---|
| `pincodes.py` | Reads `p4_pincodes.csv` into a `{pincode: Pincode}` table and merges duplicate rows |
| `serviceability.py` | Checks the input and decides on delivery and COD |
| `app.py` | HTTP server: `GET /serviceability` calls `serviceability.check` |
| `tests/` | One test file per module |

## Response

```json
{
  "pincode": "560020",
  "city": "Bengaluru",
  "serviceable": true,
  "cod_amount": 9000,
  "cod_allowed": false,
  "max_cod_amount": 5000,
  "reason_code": "COD_LIMIT_EXCEEDED",
  "reason": "Rs 9000 is above the Rs 5000 COD limit for 560020. Use prepaid payment."
}
```

`cod_allowed` is `null` when no `cod_amount` is sent. `reason_code` is one of:

| Code | When |
|---|---|
| `PINCODE_NOT_FOUND` | The pincode is not in the CSV |
| `NOT_SERVICEABLE` | The CSV says `serviceable=N` |
| `COD_NOT_AVAILABLE` | The CSV says `cod_allowed=N` |
| `COD_LIMIT_NOT_SET` | `cod_allowed=Y`, but `max_cod` is blank or 0 |
| `COD_LIMIT_EXCEEDED` | `cod_amount` is above `max_cod` |

Bad input returns HTTP 400 with `{"error": "..."}`.
