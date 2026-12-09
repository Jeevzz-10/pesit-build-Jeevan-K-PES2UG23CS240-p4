# P4 – Pincode serviceability API

## How to run

From the repo folder. It needs only Python 3.7 or later, with nothing to install:

```
python app.py
```

(On Mac or Linux, use `python3 app.py`.)

Then open: **http://127.0.0.1:8000/serviceability?pincode=560020&cod_amount=1200**

Other cases to try (change the URL):

| Query | Answer |
|---|---|
| `?pincode=560020&cod_amount=9000` | Delivers, but COD is refused: above the Rs 5000 limit |
| `?pincode=560014&cod_amount=1200` | Delivers, but COD is not offered at this pincode |
| `?pincode=560056&cod_amount=1200` | Does not deliver |
| `?pincode=560034&cod_amount=1200` | Not in our list (this is the example from the brief) |
| `?pincode=abc` | HTTP 400 with an error message |

Tests: `python -m unittest -v` (27 tests).

## Assumptions I made

1. **Pincodes not in the CSV:** a pincode missing from the CSV is not serviceable. The brief's own example, 560034, is not in the CSV.
2. **Delivery comes first:** no delivery means no COD. 560023 and 560999 say `serviceable=N, cod_allowed=Y`, and the answer is no COD.
3. **The COD limit:** `max_cod` is in rupees, and the limit itself is allowed (5000 passes on a 5000 limit, 5000.01 does not).
4. **Blank limit:** `cod_allowed=Y` with a blank `max_cod` (411045) means COD is refused. Refusing is safer than allowing an unlimited amount.
5. **Duplicate pincodes:** 411001 is listed twice (`Y,Y,10000` and `Y,N,0`). The strictest answer wins: something is allowed only if both rows allow it, and the lower limit applies. A warning is logged at startup.
6. **`cod_amount` is optional:** leave it out for a prepaid order. Then only delivery is checked, and `cod_allowed` is `null`.
7. **Invalid input** returns HTTP 400 with an error. That covers a pincode that isn't 6 digits or starts with 0, an amount that is zero, negative, not a number or has more than 2 decimals, and a parameter given twice.
8. **A "no" is a normal answer:** it returns HTTP 200 with `reason_code` and a plain-English `reason`. Delivery is checked before COD, and the first failing check is reported.
9. **Messy CSV cells:** Y/N flags ignore case and spaces, and any other value counts as N. A non-numeric limit counts as blank. Rows with an invalid pincode are skipped, with a warning.
10. **The CSV is read once at startup.** Restart the server after editing it.

## One thing the AI got wrong and how I caught it

The AI wrote a GitHub Actions workflow that tested on Python 3.8 and 3.12. The runs failed. Python 3.8 isn't available on GitHub's current Ubuntu runner, so that job failed during setup, and the 3.12 job was cancelled along with it. No test had actually run. I caught it by opening the Actions tab instead of assuming a pushed workflow passes. Fix: pin `ubuntu-24.04`, test 3.10 and 3.12, and set `fail-fast: false` so one broken job can't hide the other. I also ran the tests locally on 3.7, 3.11 and 3.12.

## One bug I hit and how I fixed it

When I started the server in the background to test it, the line that prints the URL to open never appeared, although the requests worked. Python buffers `print` output when it isn't going to a terminal, and the server loop never ends, so the buffer was never written out. Fix: `print(..., flush=True)` in `app.py`. I checked it by restarting the server and confirming the URL line shows up.

## What I would do with more time

- Confirm the open business rules with the owner: the duplicate rows, a blank limit, whether the COD limit includes shipping, and whether UPI on delivery counts as COD.
- Deploy it (for example, on Render) so the panel gets a public URL and doesn't need to run anything.
- Validate the CSV before it goes live (duplicates, blank limits, pincodes that aren't real, such as 560999), and reload it without a restart.
- Add a batch endpoint for many pincodes at once, plus an API key, rate limiting and request logs.
