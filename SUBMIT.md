# P4 – Pincode serviceability API

One endpoint, `GET /serviceability?pincode=<6 digits>&cod_amount=<rupees>`, that says whether we deliver to a pincode, whether cash on delivery (COD) is allowed for that amount, and why not when the answer is no. Plain Python standard library, so there is nothing to install. Data is read from `p4_pincodes.csv` in this repo folder.

## How to run

From the repo folder (needs only Python 3, no installs; tested on 3.10, 3.11 and 3.12):

```
python3 app.py
```

(On Windows, use `python app.py`.)

Then open this URL in a browser:

**http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200**

More to try (change the numbers in the address bar):

| URL | Answer |
|---|---|
| `http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=9000` | delivers, COD refused: above the Rs 5000 limit |
| `http://127.0.0.1:8000/serviceability?pincode=560014&cod_amount=1200` | delivers, COD not offered at this pincode |
| `http://127.0.0.1:8000/serviceability?pincode=560056&cod_amount=1200` | does not deliver |
| `http://127.0.0.1:8000/serviceability?pincode=560034&cod_amount=1200` | not in our list (this is the example from the brief) |
| `http://127.0.0.1:8000/serviceability?pincode=abc` | HTTP 400 with an error message |
| `http://127.0.0.1:8000/` | usage, clickable examples and data warnings |

Sample response:

```json
{
  "pincode": "560020",
  "city": "Bengaluru",
  "serviceable": true,
  "cod_amount": 9000,
  "cod_allowed": false,
  "max_cod_amount": 5000,
  "reason_code": "COD_LIMIT_EXCEEDED",
  "reason": "COD amount Rs 9000 is above the Rs 5000 COD limit for 560020. Use prepaid payment or a smaller amount."
}
```

Tests (24, standard library only): `python3 -m unittest -v`. They also run on GitHub Actions on every push. Port can be changed with `PORT=9000`.

## Assumptions I made

1. **The CSV is the source of truth.** It is loaded from the repo folder at startup and reloaded automatically when the file changes. If a reload fails (file missing or unreadable), the last good data keeps being served, so a bad edit cannot take the API down.
2. **Pincode not in the CSV means we do not deliver there** (`PINCODE_NOT_FOUND`). The example in the brief, 560034, is not in the CSV, so it returns "not serviceable".
3. **No delivery means no COD.** 560023 and 560999 have `serviceable=N` and `cod_allowed=Y`. Delivery is checked first, so COD is refused there.
4. **`max_cod` is in rupees and includes the limit itself:** an amount exactly equal to the limit is allowed (5000 on a 5000 limit is OK, 5000.01 is refused).
5. **`cod_allowed=Y` with a blank `max_cod` (411045) means COD is refused** (`COD_LIMIT_NOT_CONFIGURED`). Refusing is safer than allowing an unlimited amount.
6. **Duplicate pincode with rows that disagree (411001: `Y,Y,10000` and `Y,N,0`):** the strictest values are used. Delivery and COD are allowed only if every row says Y, and the lowest limit applies. The response carries a `data_warning`, and the conflict is printed at startup.
7. **`cod_amount` is optional.** If it is left out, the API only checks delivery (a prepaid order) and returns `cod_allowed: null`. A zero, negative or non-numeric amount, or one with more than 2 decimals, returns HTTP 400.
8. **A valid pincode has 6 digits and does not start with 0.** Spaces around it are trimmed. Anything else, a missing pincode, or a parameter given twice returns HTTP 400.
9. **A "no" is a normal answer: HTTP 200** with `reason_code` (for code) and `reason` (for people). HTTP 400 is only for bad input. When there are several reasons, the first failing check is given: delivery, then COD.
10. **Y/N flags ignore case and spaces.** Any other value is treated as N, and a warning is printed at startup.
11. **560999 does not look like a real Bengaluru pincode,** but it is listed, so it is used as given.

## One thing the AI got wrong and how I caught it

The AI wrote a GitHub Actions workflow that tested on Python 3.8 and 3.12, to show the code works on old Pythons. The first two CI runs failed. Python 3.8 is not available on GitHub's current Ubuntu runner, so that job failed during setup, and the 3.12 job was cancelled because of it. No test had actually run. I caught it by opening the Actions tab instead of assuming a pushed workflow is a passing one. Fix: pin `ubuntu-24.04`, test on 3.10 and 3.12, and set `fail-fast: false` so one broken version cannot hide the other.

Earlier, in the same way, the AI wrote the run command as `python app.py`. That works on Windows, but many Macs and Linux machines only have `python3`. I caught it while checking whether the "How to run" command would work on the panel's machine, and now both are given.

## One bug I hit and how I fixed it

The data has two traps that a simple loader falls into:

- **411045 has a blank `max_cod`.** Turning it straight into a number (`float("")` or `Decimal("")`) throws an error while loading. The whole server would fail to start because of one bad cell.
- **411001 appears twice with different values.** The usual `{row["pincode"]: row for row in rows}` silently keeps the last row and drops the other one. Nothing would fail; the API would just answer from whichever row came last.

Fix: blank or non-numeric limits load as "not configured" and COD is refused. Duplicates are grouped and merged strictly, with a warning. Both cases have unit tests (`test_blank_limit_means_no_cod`, `test_duplicate_pincode_merged_strictly`).

## What I would do with more time

- Ask the business owner about the open questions above: the duplicate rule, a blank limit, whether the COD limit includes shipping charges, and whether UPI on delivery counts toward the COD limit.
- Deploy it (Render or Railway) so the panel has a public URL and does not have to run anything.
- Move the data into a database with an admin upload that rejects bad rows before they go live. The CSV hot-reload is enough for one file, but not for many people editing it.
- Check pincodes against the India Post master list, which would catch entries like 560999.
- Add a batch endpoint for checking many pincodes at once, plus caching, an API key, rate limiting and request logs.
