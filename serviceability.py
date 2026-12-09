"""Decide whether we deliver to a pincode and whether COD is allowed for an amount."""

from __future__ import annotations

import re
from decimal import Decimal

from pincodes import Pincode, is_valid_pincode

AMOUNT_PATTERN = re.compile(r"[0-9]+(\.[0-9]{1,2})?")  # rupees, up to 2 decimals


class InvalidInput(ValueError):
    """The request itself is wrong (answered with HTTP 400)."""


def check(pincodes: dict[str, Pincode], raw_pincode: str | None, raw_cod_amount: str | None) -> dict:
    pincode = parse_pincode(raw_pincode)
    cod_amount = parse_cod_amount(raw_cod_amount)
    entry = pincodes.get(pincode)

    problem = _delivery_problem(pincode, entry)
    serviceable = problem is None
    if serviceable and cod_amount is not None:
        problem = _cod_problem(pincode, entry, cod_amount)

    return {
        "pincode": pincode,
        "city": entry.city if entry else None,
        "serviceable": serviceable,
        "cod_amount": _as_number(cod_amount),
        "cod_allowed": None if cod_amount is None else problem is None,
        "max_cod_amount": _as_number(entry.max_cod) if serviceable and _offers_cod(entry) else None,
        "reason_code": problem[0] if problem else None,
        "reason": problem[1] if problem else None,
    }


def parse_pincode(raw: str | None) -> str:
    pincode = (raw or "").strip()
    if not is_valid_pincode(pincode):
        raise InvalidInput("pincode must be 6 digits and cannot start with 0, e.g. 560020")
    return pincode


def parse_cod_amount(raw: str | None) -> Decimal | None:
    text = (raw or "").strip()
    if text == "":
        return None  # prepaid order: only delivery is checked
    if not AMOUNT_PATTERN.fullmatch(text) or Decimal(text) == 0:
        raise InvalidInput("cod_amount must be a positive amount in rupees, e.g. 1200 or 1200.50")
    return Decimal(text)


def _delivery_problem(pincode: str, entry: Pincode | None) -> tuple[str, str] | None:
    if entry is None:
        return "PINCODE_NOT_FOUND", f"We do not deliver to {pincode}: it is not in our pincode list."
    if not entry.serviceable:
        return "NOT_SERVICEABLE", f"We do not deliver to {pincode} ({entry.city})."
    return None


def _cod_problem(pincode: str, entry: Pincode, amount: Decimal) -> tuple[str, str] | None:
    if not entry.cod_allowed:
        return "COD_NOT_AVAILABLE", f"Cash on delivery is not available for {pincode}. Use prepaid payment."
    if not _offers_cod(entry):
        return "COD_LIMIT_NOT_SET", f"Cash on delivery is not available for {pincode}: no COD limit is set."
    if amount > entry.max_cod:
        return (
            "COD_LIMIT_EXCEEDED",
            f"Rs {amount} is above the Rs {entry.max_cod} COD limit for {pincode}. Use prepaid payment.",
        )
    return None


def _offers_cod(entry: Pincode) -> bool:
    return entry.cod_allowed and entry.max_cod is not None and entry.max_cod > 0


def _as_number(amount: Decimal | None) -> int | float | None:
    if amount is None:
        return None
    return int(amount) if amount == amount.to_integral_value() else float(amount)
