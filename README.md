# P4 - Pincode serviceability API

Small HTTP API that answers: do we deliver to this pincode, and is cash on delivery (COD) allowed for this order amount?

```
python3 app.py        # Windows: python app.py
```

Open http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200

No dependencies (Python 3 standard library; tested on 3.10, 3.11, 3.12). Data: `p4_pincodes.csv`, loaded from this repo folder and reloaded automatically when it changes.
Tests: `python3 -m unittest -v`

See [SUBMIT.md](SUBMIT.md) for assumptions and notes.

## API

### `GET /serviceability`

| Query param | Required | Meaning |
|---|---|---|
| `pincode` | yes | 6 digits, not starting with 0 |
| `cod_amount` | no | Order amount to collect in cash, in rupees (up to 2 decimals). Leave it out for a prepaid order. |

Response (HTTP 200):

| Field | Meaning |
|---|---|
| `serviceable` | `true` if we deliver to this pincode |
| `cod_allowed` | `true` / `false` for the given amount; `null` if `cod_amount` was not given |
| `max_cod_amount` | COD limit for this pincode in rupees; `null` if COD is not offered there |
| `reason_code` | Machine-readable reason when an answer is no; `null` otherwise |
| `reason` | The same reason in plain English |
| `data_warning` | Only present when the data for this pincode is inconsistent |

Reason codes, in the order they are checked:

| `reason_code` | When |
|---|---|
| `PINCODE_NOT_FOUND` | Pincode is not in the CSV |
| `NOT_SERVICEABLE` | Pincode is listed with `serviceable=N` |
| `COD_NOT_AVAILABLE` | We deliver, but `cod_allowed=N` |
| `COD_LIMIT_NOT_CONFIGURED` | `cod_allowed=Y`, but `max_cod` is blank or 0 |
| `COD_LIMIT_EXCEEDED` | `cod_amount` is above `max_cod` (equal to it is allowed) |

Bad input (missing or invalid pincode, bad amount, a parameter given twice) returns HTTP 400 with `{"error": "..."}`.

### Other endpoints

- `GET /`: usage, example links, number of pincodes loaded and data warnings
- `GET /health`: `{"status": "ok", "pincodes_loaded": N}`
