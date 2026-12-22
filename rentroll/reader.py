"""Read an Excel or CSV rent roll as a grid, and find where the table starts."""

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

# "Total", "Grand total:", "Total rent", "Total for Kiln Yard", but not a tenant called "Total Fitness Ltd"
TOTAL = re.compile(r"^\s*(grand\s+|sub[-\s]*)?totals?\s*(:|((for|rent|area)\b.*))?\s*$", re.I)
SUBTOTAL = re.compile(r"^\s*sub", re.I)


@dataclass
class Row:
    number: int  # row number in the source file, as Excel shows it
    values: list


@dataclass
class Sheet:
    path: Path
    sha256: str
    name: str
    headers: list[str]
    preamble: list[str]
    rows: list[Row]
    totals: list[Row] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        """Same headers in the same order means the same mapping applies."""
        key = "|".join(re.sub(r"\W+", " ", h).strip().lower() for h in self.headers)
        return hashlib.sha256(key.encode()).hexdigest()[:12]


def cell_ref(column: int, row: int) -> str:
    return f"{get_column_letter(column + 1)}{row}"


def is_blank(value) -> bool:
    return value is None or not str(value).strip()


def _grid(path: Path) -> tuple[str, list[list]]:
    if path.suffix.lower() == ".csv":
        return "csv", _read_csv(path)
    if path.suffix.lower() in {".xlsx", ".xlsm"}:
        ws = load_workbook(path, data_only=True).worksheets[0]
        return ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    raise ValueError(f"unsupported file type: {path.suffix}")


def _read_csv(path: Path) -> list[list]:
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252")  # what Excel on Windows writes for a plain CSV
    # Whichever separator is most common in the widest line is the one in use
    widest = max(text.splitlines(), key=lambda line: max(map(line.count, ",;\t")), default="")
    delimiter = max(",;\t", key=widest.count)
    return [list(r) for r in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)]


def _looks_like_label(value) -> bool:
    return isinstance(value, str) and bool(re.search(r"[A-Za-z]", value))


def _find_header(grid: list[list]) -> int:
    """The header is the first row that is mostly labels and about as wide as the table."""
    width = max((sum(not is_blank(v) for v in r) for r in grid), default=0)
    for i, row in enumerate(grid[:40]):
        filled = [v for v in row if not is_blank(v)]
        labels = [v for v in filled if _looks_like_label(v)]
        if len(filled) >= max(3, width * 0.7) and len(labels) >= len(filled) * 0.9:
            return i
    raise ValueError("could not find a header row in the first 40 rows")


def read(path: str | Path) -> Sheet:
    path = Path(path)
    name, grid = _grid(path)
    at = _find_header(grid)
    headers = ["" if is_blank(v) else " ".join(str(v).split()) for v in grid[at]]
    while headers and not headers[-1]:
        headers.pop()

    rows, totals = [], []
    for number, values in enumerate(grid[at + 1 :], start=at + 2):
        values = (values + [None] * len(headers))[: len(headers)]
        if all(is_blank(v) for v in values):
            continue
        first = next(v for v in values if not is_blank(v))
        (totals if TOTAL.match(str(first)) else rows).append(Row(number, values))

    preamble = [" ".join(str(v) for v in r if not is_blank(v)) for r in grid[:at]]
    return Sheet(
        path=path,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        name=name,
        headers=headers,
        preamble=[p for p in preamble if p],
        rows=rows,
        totals=totals,
    )
