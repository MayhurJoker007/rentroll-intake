"""Apply an approved mapping. Every number and date is parsed here, by code, from the source cell."""

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .mapping import FIELDS, Mapping
from .reader import SUBTOTAL, Row, Sheet, cell_ref, is_blank

SQFT_TO_SQM = Decimal("0.09290304")
PER_YEAR = {"annual": 1, "quarterly": 4, "monthly": 12}
VACANT = re.compile(r"^\s*(vacant|void|available|to let)\b", re.I)
DATE_FORMATS = {
    "dmy": ("%d/%m/%Y", "%d/%m/%y"),
    "mdy": ("%m/%d/%Y", "%m/%d/%y"),
    "any": ("%Y/%m/%d", "%d/%b/%Y", "%d/%B/%Y", "%d/%b/%y"),
}


@dataclass
class Issue:
    severity: str  # ERROR blocks release, WARN is reported
    check: str
    detail: str
    row: int | None = None


@dataclass
class Origin:
    cell: str
    raw: str
    rule: str


@dataclass
class Record:
    row: int
    unit: str | None = None
    tenant: str | None = None
    lease_start: date | None = None
    lease_end: date | None = None
    area_sqm: Decimal | None = None
    annual_rent: Decimal | None = None
    vacant: bool = False
    origins: dict[str, Origin] = field(default_factory=dict)


def money(value) -> Decimal:
    """'£24,500.00', '(1,200)', '24 500,50' and 24500 all parse. Anything doubtful raises."""
    if isinstance(value, bool):
        raise ValueError("not a number")
    if isinstance(value, (int, float, Decimal)):
        number = Decimal(str(value))
        if not number.is_finite():
            raise ValueError("not a number")
        return number
    text = re.sub(r"^-\s*([£€$R])", r"\1-", value.strip())
    text = re.sub(r"^(GBP|EUR|USD|ZAR|[£€$R])\s*|\s*(GBP|EUR|USD|ZAR|[£€$])$", "", text)
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()").strip()
    if re.fullmatch(r"-?\d{1,3}([, \u00a0]\d{3})+(\.\d+)?", text):
        text = re.sub(r"[, \u00a0]", "", text)
    elif re.fullmatch(r"-?(\d{1,3}([. \u00a0]\d{3})+|\d+),\d{1,2}", text):
        text = re.sub(r"[. \u00a0]", "", text).replace(",", ".")
    elif re.fullmatch(r"-?[1-9]\d{0,2}\.\d{3}", text):
        raise ValueError("could be thousands or a decimal")  # 1.234 is 1234 in much of Europe
    elif not re.fullmatch(r"-?\d+(\.\d+)?", text):
        raise ValueError("not a number")
    try:
        number = Decimal(text)
    except InvalidOperation as e:
        raise ValueError("not a number") from e
    return -number if negative else number


def _parse_date(text: str, order: str) -> date | None:
    text = re.sub(r"[-. ]+", "/", text.strip())
    for fmt in DATE_FORMATS[order]:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def date_order(texts: list[str]) -> tuple[str, bool]:
    """Work out day-first or month-first from the whole file. Returns (order, was it certain)."""
    numeric = [t for t in texts if _parse_date(t, "any") is None]
    dmy = sum(_parse_date(t, "dmy") is not None for t in numeric)
    mdy = sum(_parse_date(t, "mdy") is not None for t in numeric)
    if mdy > dmy:
        return "mdy", True
    return "dmy", dmy > mdy or not numeric


def _round(number: Decimal) -> Decimal:
    return number.quantize(Decimal("0.01"), ROUND_HALF_UP)


def convert(sheet: Sheet, mapping: Mapping) -> tuple[list[Record], list[Issue]]:
    issues: list[Issue] = []
    cols = {f: mapping.column(f) for f in FIELDS}
    dates = [
        str(r.values[cols[f]])
        for r in sheet.rows
        for f in ("lease_start", "lease_end")
        if cols[f] is not None and isinstance(r.values[cols[f]], str) and r.values[cols[f]].strip()
    ]
    order, certain = date_order(dates)
    if not certain:
        issues.append(
            Issue("WARN", "date_order", "every date could be day-first or month-first; read as day-first")
        )

    records = []
    for row in sheet.rows:
        unit = row.values[cols["unit"]]
        rent = row.values[cols["rent"]]
        if is_blank(unit) and is_blank(rent):
            text = next(str(v) for v in row.values if not is_blank(v))
            issues.append(Issue("WARN", "ignored_row", f"no unit and no rent: '{text[:60]}'", row.number))
            continue
        records.append(_record(row, cols, mapping, order, issues))
    issues += _check_totals(sheet, records, cols, mapping)
    return records, issues


def _record(row: Row, cols: dict, mapping: Mapping, order: str, issues: list[Issue]) -> Record:
    rec = Record(row=row.number)

    def take(field: str, target: str, rule: str, parse):
        col = cols[field]
        if col is None or is_blank(row.values[col]):
            return
        raw = row.values[col]
        cell = cell_ref(col, row.number)
        rec.origins[target] = Origin(cell, str(raw), rule)
        try:
            setattr(rec, target, parse(raw))
        except ValueError:
            issues.append(Issue("ERROR", "unreadable", f"{field} in {cell} is '{raw}'", row.number))

    def day(raw) -> date:
        if isinstance(raw, datetime):
            return raw.date()
        parsed = _parse_date(str(raw), "any") or _parse_date(str(raw), order)
        if parsed is None:
            raise ValueError("not a date")
        return parsed

    basis = mapping.proposal.rent_basis
    sqft = mapping.proposal.area_unit == "sqft"
    take("unit", "unit", "as written", lambda v: " ".join(str(v).split()))
    take("tenant", "tenant", "as written", lambda v: " ".join(str(v).split()))
    take("lease_start", "lease_start", f"date, {order}", day)
    take("lease_end", "lease_end", f"date, {order}", day)
    take(
        "area",
        "area_sqm",
        "sq ft x 0.09290304" if sqft else "square metres",
        lambda v: _round(money(v) * (SQFT_TO_SQM if sqft else 1)),
    )
    take(
        "rent",
        "annual_rent",
        f"{basis} x {PER_YEAR[basis]}",
        lambda v: _round(money(v) * PER_YEAR[basis]),
    )
    rec.vacant = rec.tenant is None or bool(VACANT.match(rec.tenant))
    return rec


def _check_totals(sheet, records, cols, mapping) -> list[Issue]:
    """If the file states its own total, our rows have to add up to it."""
    totals = [t for t in sheet.totals if not SUBTOTAL.match(next(str(v) for v in t.values if not is_blank(v)))]
    if not totals:
        return [Issue("WARN", "no_total", "the file has no total row to check against")]
    last = totals[-1]
    raw = last.values[cols["rent"]]
    if is_blank(raw):
        return [Issue("WARN", "no_total", "the total row has no rent figure", last.number)]
    try:
        stated = _round(money(raw) * PER_YEAR[mapping.proposal.rent_basis])
    except ValueError:
        return [Issue("ERROR", "unreadable", f"total rent is '{raw}'", last.number)]
    ours = sum((r.annual_rent or Decimal(0) for r in records), Decimal(0))
    if ours == stated:
        return []
    detail = f"rows add up to {ours:,.2f} a year, the file says {stated:,.2f} (difference {ours - stated:,.2f})"
    return [Issue("ERROR", "total_mismatch", detail, last.number)]
