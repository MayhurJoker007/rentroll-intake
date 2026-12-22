"""The mapping: which column is which, and what units it is in.

A mapping holds decisions, never data. Whoever proposes it (rules or a model), it has to pass
`problems()` and then be approved by a person before a file can be loaded with it.
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

Field = Literal["unit", "tenant", "lease_start", "lease_end", "area", "rent"]
FIELDS: tuple[str, ...] = ("unit", "tenant", "lease_start", "lease_end", "area", "rent")
REQUIRED = {"unit", "tenant", "lease_end", "rent"}


class ColumnChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Field
    column: int
    sure: bool
    reason: str


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    columns: list[ColumnChoice]
    rent_basis: Literal["annual", "quarterly", "monthly", "unclear"]
    area_unit: Literal["sqft", "sqm", "unclear"]


class Mapping(BaseModel):
    fingerprint: str
    headers: list[str]
    proposal: Proposal
    proposed_by: str
    approved_by: str | None = None

    def column(self, field: str) -> int | None:
        return next((c.column for c in self.proposal.columns if c.field == field), None)


def problems(proposal: Proposal, headers: list[str]) -> list[str]:
    """Everything that makes a proposal unusable. Empty means it can go to a person."""
    found = []
    fields = [c.field for c in proposal.columns]
    columns = [c.column for c in proposal.columns]
    for c in proposal.columns:
        if not 0 <= c.column < len(headers):
            found.append(f"{c.field}: column {c.column} does not exist")
    found += [f"{f}: mapped twice" for f in sorted({f for f in fields if fields.count(f) > 1})]
    found += [
        f"column {c} used for more than one field"
        for c in sorted({c for c in columns if columns.count(c) > 1})
    ]
    found += [f"{f}: required, but no column chosen" for f in sorted(REQUIRED - set(fields))]
    if proposal.rent_basis == "unclear":
        found.append("rent basis is unclear: set annual, quarterly or monthly")
    if "area" in fields and proposal.area_unit == "unclear":
        found.append("area unit is unclear: set sqft or sqm")
    return found


def path_for(folder: Path, fingerprint: str) -> Path:
    return folder / f"{fingerprint}.json"


def save(folder: Path, mapping: Mapping) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = path_for(folder, mapping.fingerprint)
    path.write_text(mapping.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def load(folder: Path, fingerprint: str) -> Mapping | None:
    path = path_for(folder, fingerprint)
    if not path.exists():
        return None
    return Mapping.model_validate(json.loads(path.read_text(encoding="utf-8")))
