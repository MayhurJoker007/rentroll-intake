"""Compare the released rent roll with what the accounting system billed."""

import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

from .transform import money

TOLERANCE = Decimal("0.05")  # annual rent / 4 does not always divide to the penny


def read_billing(path: str | Path, invoices_per_year: int) -> dict[str, Decimal]:
    """Invoice export with `unit` and `net` columns, one billing period. Credits are negative."""
    billed: dict[str, Decimal] = defaultdict(Decimal)
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        for line in csv.DictReader(f):
            billed[line["unit"].strip()] += money(line["net"]) * invoices_per_year
    return dict(billed)


def reconcile(roll: list[tuple[str, Decimal]], billed: dict[str, Decimal]) -> list[tuple]:
    """One line per unit: (unit, status, contracted, billed)."""
    remaining = {k.casefold(): (k, v) for k, v in billed.items()}
    result = []
    for unit, rent in roll:
        _, amount = remaining.pop(unit.casefold(), (None, None))
        if amount is None:
            status = "not_billed"
        elif rent is not None and abs(rent - amount) <= TOLERANCE:
            status = "matched"
        else:
            status = "amount_mismatch"
        result.append((unit, status, rent, amount))
    result += [(unit, "billed_not_on_roll", None, amount) for unit, amount in remaining.values()]
    return result
