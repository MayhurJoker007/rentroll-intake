"""Business checks on converted records, before anything can be released."""

from collections import defaultdict
from datetime import date
from decimal import Decimal

from .transform import Issue, Record

BIG_CHANGE = Decimal("0.5")


def run(records: list[Record], as_of: date, previous_rent: Decimal | None = None) -> list[Issue]:
    if not records:
        return [Issue("ERROR", "no_units", "no units were found in the file")]
    issues = []
    seen = defaultdict(list)
    for r in records:
        if r.unit is None:
            issues.append(Issue("ERROR", "missing_unit", "row has no unit", r.row))
        else:
            seen[r.unit.casefold()].append(r)
        if r.vacant and r.annual_rent:
            issues.append(
                Issue("ERROR", "vacant_with_rent", f"{r.unit} is vacant but has rent of {r.annual_rent:,.2f}", r.row)
            )
        if not r.vacant:
            if "annual_rent" not in r.origins:
                issues.append(Issue("ERROR", "missing_rent", f"{r.unit} is let but has no rent", r.row))
            elif r.annual_rent is not None and r.annual_rent <= 0:
                issues.append(Issue("WARN", "zero_rent", f"{r.unit} is let at {r.annual_rent:,.2f}", r.row))
            if "lease_end" not in r.origins:
                issues.append(Issue("WARN", "missing_lease_end", f"{r.unit} has no lease end", r.row))
            elif r.lease_end and r.lease_end < as_of:
                issues.append(Issue("WARN", "expired_lease", f"{r.unit} expired on {r.lease_end}", r.row))
        if r.lease_start and r.lease_end and r.lease_end <= r.lease_start:
            issues.append(
                Issue("ERROR", "lease_dates", f"{r.unit} ends {r.lease_end}, starts {r.lease_start}", r.row)
            )
    for rows in seen.values():
        for r in rows[1:]:
            issues.append(
                Issue("ERROR", "duplicate_unit", f"{r.unit} is already on row {rows[0].row}", r.row)
            )
    if previous_rent:
        total = sum((r.annual_rent or Decimal(0) for r in records), Decimal(0))
        change = (total - previous_rent) / previous_rent
        if abs(change) > BIG_CHANGE:
            issues.append(
                Issue(
                    "ERROR",
                    "rent_jump",
                    f"total rent moved {change:+.0%} since the last release; has the rent basis changed?",
                )
            )
    return issues
