"""Labelled layouts for scoring a proposer. All invented. `expect` is field -> column number."""

from datetime import datetime

D = datetime(2024, 6, 24)
E = datetime(2029, 6, 23)

CASES = [
    {
        "name": "plain",
        "above": [],
        "headers": ["Unit", "Tenant", "Lease Start", "Lease End", "Area (sqm)", "Annual Rent"],
        "row": ["1A", "Alder Books", D, E, 120, 24000],
        "expect": {"unit": 0, "tenant": 1, "lease_start": 2, "lease_end": 3, "area": 4, "rent": 5},
        "rent_basis": "annual",
        "area_unit": "sqm",
    },
    {
        "name": "uk_agent_with_erv_and_break",
        "above": ["Tenancy Schedule", "All figures in GBP"],
        "headers": [
            "Demise", "Occupier", "Term from", "Break option", "Term to", "NIA (sq ft)", "ERV pa", "Passing rent pa",
        ],
        "row": ["Unit 1", "Harrow Ltd", D, D, E, 4200, 71400, 63000],
        "expect": {"unit": 0, "tenant": 1, "lease_start": 2, "lease_end": 4, "area": 5, "rent": 7},
        "rent_basis": "annual",
        "area_unit": "sqft",
    },
    {
        "name": "us_system_codes",
        "above": [],
        "headers": ["Bldg", "Suite", "Lessee", "LCD", "LXD", "RSF", "Base Rent/Mo", "Base Rent PSF", "Sec. Dep."],
        "row": ["B1", "200", "Juniper Dental", D, E, 2150, 5375, 30, 10750],
        "expect": {"unit": 1, "tenant": 2, "lease_start": 3, "lease_end": 4, "area": 5, "rent": 6},
        "rent_basis": "monthly",
        "area_unit": "sqft",
    },
    {
        "name": "market_rent_first",
        "above": ["Rents shown per quarter"],
        "headers": ["Unit Ref", "Market Rent", "Contract Rent", "Trading Name", "Expiry", "GIA m2"],
        "row": ["S-04", 9000, 8250, "Kite Cycles", E, 88],
        "expect": {"unit": 0, "tenant": 3, "lease_end": 4, "area": 5, "rent": 2},
        "rent_basis": "quarterly",
        "area_unit": "sqm",
    },
    {
        "name": "arrears_report_lookalike",
        "above": [],
        "headers": [
            "Ref", "Leaseholder", "Current until", "Next review", "Rent p.c.m.", "Arrears", "Service charge pa",
        ],
        "row": ["F12", "Mallow Yoga", E, D, 1450, 0, 2100],
        "expect": {"unit": 0, "tenant": 1, "lease_end": 2, "rent": 4},
        "rent_basis": "monthly",
        "area_unit": "unclear",
    },
    {
        "name": "basis_not_stated",
        "above": ["Rent roll"],
        "headers": ["Unit", "Tenant", "Lease expiry", "Floor area", "Rent"],
        "row": ["7", "Fennel Kitchen", E, 140, 2300],
        "expect": {"unit": 0, "tenant": 1, "lease_end": 2, "area": 3, "rent": 4},
        "rent_basis": "unclear",
        "area_unit": "unclear",
    },
]
