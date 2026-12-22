"""Writes the sample files. Every property, tenant and figure is invented."""

import csv
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

HERE = Path(__file__).parent


def book(name: str, title: str, rows: list[list]):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    wb.save(HERE / name)


def d(y, m, day):
    return datetime(y, m, day)


# A managing agent's schedule: title rows, headers the synonym list doesn't know, two rent columns
KILN = [
    ["Kiln Yard - Tenancy Schedule"],
    ["As at 30 September 2026. All figures in GBP"],
    [],
    ["Demise", "Occupier", "Term from", "Break option", "Term to", "NIA (sq ft)", "ERV pa", "Passing rent pa"],
    ["Unit 1", "Harrow & Finch Ltd", d(2022, 3, 25), d(2027, 3, 25), d(2032, 3, 24), 4200, 71400, "£63,000"],
    ["Unit 2", "Oddfellow Coffee Roasters", d(2024, 6, 24), None, d(2029, 6, 23), 1850, 33300, "£31,450"],
    ["Unit 3", "Vacant", None, None, None, 2100, 37800, None],
    ["Unit 4", "Bramble Physio LLP", d(2021, 9, 29), None, d(2026, 9, 28), 1600, 28800, "£24,800"],
    ["Unit 5", "Northlight Print Co", d(2023, 12, 25), d(2026, 12, 25), d(2028, 12, 24), 3900, 66300, "£58,500"],
    [],
    ["Total", None, None, None, None, 13650, 237600, "£177,750"],
]
book("kiln_yard.xlsx", "Tenancy Schedule", KILN)

# The same schedule with the kind of mistakes that get through: a repeated unit, rent on a vacant
# unit, a typed letter O, and a total nobody updated
broken = [list(r) for r in KILN]
broken[1] = ["As at 31 December 2026. All figures in GBP"]
broken[6][7] = "£37,800"
broken[7][7] = "£24,8OO"
broken.insert(9, list(broken[8]))
book("kiln_yard_december_broken.xlsx", "Tenancy Schedule", broken)

# A system export: US dates, monthly rent, headers the synonym list knows
with (HERE / "mill_street_export.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(
        [
            ["Unit No", "Tenant Name", "Lease From", "Lease To", "Area (sqm)", "Monthly Rent"],
            ["101", "Copper Kettle Kitchens", "02/01/2024", "01/31/2029", "182.5", "4,150.00"],
            ["102", "Dovetail Joinery", "07/15/2023", "07/14/2028", "240", "5,020.50"],
            ["103", "VACANT", "", "", "95", ""],
            ["104", "Saltmarsh Studios", "11/01/2025", "10/31/2030", "310", "6,875.00"],
            ["Total", "", "", "", "827.5", "16,045.50"],
        ]
    )

# One quarter of invoices for Kiln Yard, as an accounting system would export them
with (HERE / "kiln_yard_invoices_q4.csv").open("w", newline="", encoding="utf-8") as f:
    csv.writer(f).writerows(
        [
            ["invoice", "unit", "contact", "net"],
            ["INV-2041", "Unit 1", "Harrow & Finch Ltd", "15750.00"],
            ["INV-2042", "Unit 2", "Oddfellow Coffee Roasters", "7362.50"],
            ["INV-2043", "Unit 4", "Bramble Physio LLP", "6200.00"],
            ["INV-2044", "Unit 6", "Quill & Co", "3000.00"],
        ]
    )
