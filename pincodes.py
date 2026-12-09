"""Load p4_pincodes.csv into a {pincode: Pincode} lookup table."""

from __future__ import annotations

import csv
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

CSV_PATH = Path(__file__).parent / "p4_pincodes.csv"
PINCODE_PATTERN = re.compile(r"[1-9][0-9]{5}")  # 6 digits, never starts with 0

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pincode:
    pincode: str
    city: str
    serviceable: bool
    cod_allowed: bool
    max_cod: Decimal | None  # None when the CSV cell is blank or not a number


def is_valid_pincode(text: str) -> bool:
    return PINCODE_PATTERN.fullmatch(text) is not None


def load_pincodes(path: Path = CSV_PATH) -> dict[str, Pincode]:
    pincodes: dict[str, Pincode] = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            entry = _parse_row(row)
            if entry is None:
                log.warning("line %d: invalid pincode %r, row skipped", line, row.get("pincode"))
                continue
            if entry.pincode in pincodes:
                log.warning("line %d: pincode %s is listed again, using the strictest values", line, entry.pincode)
                entry = _strictest(pincodes[entry.pincode], entry)
            pincodes[entry.pincode] = entry
    return pincodes


def _parse_row(row: dict) -> Pincode | None:
    def cell(name: str) -> str:
        return (row.get(name) or "").strip()

    if not is_valid_pincode(cell("pincode")):
        return None
    return Pincode(
        pincode=cell("pincode"),
        city=cell("city"),
        serviceable=cell("serviceable").upper() == "Y",
        cod_allowed=cell("cod_allowed").upper() == "Y",
        max_cod=_parse_amount(cell("max_cod")),
    )


def _parse_amount(text: str) -> Decimal | None:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def _strictest(a: Pincode, b: Pincode) -> Pincode:
    """Two rows for one pincode: allow something only if both rows allow it."""
    return Pincode(
        pincode=a.pincode,
        city=a.city,
        serviceable=a.serviceable and b.serviceable,
        cod_allowed=a.cod_allowed and b.cod_allowed,
        max_cod=None if a.max_cod is None or b.max_cod is None else min(a.max_cod, b.max_cod),
    )
