"""DuckDB storage: records, where each value came from, issues, and the release gate."""

from datetime import date
from decimal import Decimal

import duckdb

from .reader import Sheet
from .transform import Issue, Record

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    sha256 VARCHAR, property VARCHAR, name VARCHAR, sheet VARCHAR, as_of DATE, fingerprint VARCHAR,
    loaded_at TIMESTAMP DEFAULT current_timestamp,
    released_by VARCHAR, released_at TIMESTAMP, override_reason VARCHAR,
    PRIMARY KEY (sha256, property, as_of));
CREATE TABLE IF NOT EXISTS records (
    sha256 VARCHAR, property VARCHAR, as_of DATE, source_row INTEGER, unit VARCHAR, tenant VARCHAR,
    lease_start DATE, lease_end DATE, area_sqm DECIMAL(18,2), annual_rent DECIMAL(18,2), vacant BOOLEAN);
CREATE TABLE IF NOT EXISTS origins (
    sha256 VARCHAR, property VARCHAR, as_of DATE, source_row INTEGER, field VARCHAR, cell VARCHAR,
    raw VARCHAR, rule VARCHAR);
CREATE TABLE IF NOT EXISTS issues (
    sha256 VARCHAR, property VARCHAR, as_of DATE, severity VARCHAR, check_name VARCHAR, detail VARCHAR,
    source_row INTEGER);
CREATE OR REPLACE VIEW rent_roll AS
    SELECT r.* FROM records r JOIN (
        SELECT property, arg_max(sha256, (as_of, released_at)) sha256, arg_max(as_of, (as_of, released_at)) as_of
        FROM files WHERE released_at IS NOT NULL GROUP BY property
    ) latest USING (property, sha256, as_of);
"""


class GateError(Exception):
    pass


class Store:
    def __init__(self, path: str = "rentroll.duckdb"):
        self.db = duckdb.connect(str(path))
        self.db.execute(SCHEMA)

    def _rows(self, sql: str, *args) -> list[tuple]:
        return self.db.execute(sql, list(args)).fetchall()

    def is_loaded(self, sha: str, prop: str, as_of: date) -> bool:
        return bool(
            self._rows("SELECT 1 FROM files WHERE sha256=? AND property=? AND as_of=?", sha, prop, as_of)
        )

    def previous_rent(self, prop: str, as_of: date) -> Decimal | None:
        """Total rent of the last release before this date."""
        rows = self._rows(
            """SELECT sum(r.annual_rent) FROM files f JOIN records r USING (sha256, property, as_of)
               WHERE f.property=? AND f.released_at IS NOT NULL AND f.as_of < ?
               GROUP BY f.sha256, f.as_of, f.released_at ORDER BY f.as_of DESC, f.released_at DESC LIMIT 1""",
            prop,
            as_of,
        )
        return rows[0][0] if rows else None

    def save(self, sheet: Sheet, prop: str, as_of: date, records: list[Record], issues: list[Issue]):
        key = (sheet.sha256, prop, as_of)
        self.db.begin()
        try:
            self.db.execute(
                "INSERT INTO files (sha256, property, as_of, name, sheet, fingerprint) VALUES (?,?,?,?,?,?)",
                [*key, sheet.path.name, sheet.name, sheet.fingerprint],
            )
            for r in records:
                self.db.execute(
                    "INSERT INTO records VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    [*key, r.row, r.unit, r.tenant, r.lease_start, r.lease_end, r.area_sqm, r.annual_rent, r.vacant],
                )
                for name, o in r.origins.items():
                    self.db.execute(
                        "INSERT INTO origins VALUES (?,?,?,?,?,?,?,?)", [*key, r.row, name, o.cell, o.raw, o.rule]
                    )
            for i in issues:
                self.db.execute(
                    "INSERT INTO issues VALUES (?,?,?,?,?,?,?)", [*key, i.severity, i.check, i.detail, i.row]
                )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def release(self, sha_prefix: str, by: str, override: str | None = None) -> str:
        """Same rule as my QC gate: errors block release unless someone writes down why."""
        rows = self._rows(
            "SELECT sha256, property, as_of, name, released_at FROM files WHERE starts_with(sha256, ?)", sha_prefix
        )
        if len(rows) != 1:
            raise GateError(f"{len(rows)} loads match '{sha_prefix}'")
        sha, prop, as_of, name, released = rows[0]
        if released:
            raise GateError(f"{name} is already released")
        errors = self._rows(
            "SELECT count(*) FROM issues WHERE sha256=? AND property=? AND as_of=? AND severity='ERROR'",
            sha,
            prop,
            as_of,
        )[0][0]
        if errors and not (override or "").strip():
            raise GateError(f"{name} has {errors} error(s); fix the file or give an override reason")
        self.db.execute(
            """UPDATE files SET released_by=?, released_at=current_timestamp, override_reason=?
               WHERE sha256=? AND property=? AND as_of=?""",
            [by, override if errors else None, sha, prop, as_of],
        )
        return name

    def trace(self, prop: str, unit: str, field: str) -> list[tuple]:
        """Where a released figure came from: file, sheet, cell, original text and rule."""
        if field not in {"unit", "tenant", "lease_start", "lease_end", "area_sqm", "annual_rent"}:
            raise ValueError(f"unknown field: {field}")
        return self._rows(
            f"""SELECT CAST(r.{field} AS VARCHAR), f.name, f.sheet, o.cell, o.raw, o.rule, f.released_by
                FROM rent_roll r JOIN files f USING (sha256, property, as_of)
                JOIN origins o USING (sha256, property, as_of, source_row)
                WHERE r.property=? AND lower(r.unit)=lower(?) AND o.field=?""",
            prop,
            unit,
            field,
        )

    def released_rents(self, prop: str) -> list[tuple[str, Decimal]]:
        return self._rows(
            "SELECT unit, annual_rent FROM rent_roll WHERE property=? AND NOT vacant ORDER BY source_row", prop
        )
