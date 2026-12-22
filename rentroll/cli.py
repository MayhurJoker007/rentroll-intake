import argparse
import sys
from datetime import date
from pathlib import Path

from . import checks, mapping
from .propose import ClaudeProposer, ProposalError, propose
from .reader import read
from .reconcile import read_billing, reconcile
from .store import GateError, Store
from .transform import convert


def show_mapping(m: mapping.Mapping):
    print(f"mapping {m.fingerprint}, proposed by {m.proposed_by}")
    for c in m.proposal.columns:
        header = m.headers[c.column] if 0 <= c.column < len(m.headers) else "?"
        print(f"  {c.field:<12} <- {header!r}{'' if c.sure else '  (not sure)'}  {c.reason}")
    print(f"  rent is {m.proposal.rent_basis}, area is in {m.proposal.area_unit}")
    for p in mapping.problems(m.proposal, m.headers):
        print(f"  PROBLEM  {p}")


def cmd_propose(a) -> int:
    sheet = read(a.file)
    existing = mapping.load(a.mappings, sheet.fingerprint)
    if existing and existing.approved_by:
        print(f"already approved by {existing.approved_by}, nothing to do")
        return 0
    proposal, by = propose(sheet, ClaudeProposer() if a.ai else None)
    m = mapping.Mapping(
        fingerprint=sheet.fingerprint, headers=sheet.headers, proposal=proposal, proposed_by=by
    )
    path = mapping.save(a.mappings, m)
    show_mapping(m)
    print(f"saved to {path}. Check it, edit it if needed, then approve it.")
    return 0


def cmd_approve(a) -> int:
    m = mapping.load(a.mappings, a.fingerprint)
    if m is None:
        print("no such mapping")
        return 1
    if mapping.problems(m.proposal, m.headers):
        show_mapping(m)
        return 1
    m.approved_by = a.by
    mapping.save(a.mappings, m)
    print(f"mapping {a.fingerprint} approved by {a.by}")
    return 0


def cmd_load(a) -> int:
    sheet = read(a.file)
    m = mapping.load(a.mappings, sheet.fingerprint)
    if m is None or not m.approved_by:
        print(f"no approved mapping for this layout ({sheet.fingerprint}); run propose, then approve")
        return 1
    bad = mapping.problems(m.proposal, sheet.headers)
    if bad:
        print("approved mapping is not usable: " + "; ".join(bad))
        return 1
    store = Store(a.db)
    if store.is_loaded(sheet.sha256, a.property, a.as_of):
        print("this exact file is already loaded for that property and date")
        return 0
    records, issues = convert(sheet, m)
    issues += checks.run(records, a.as_of, store.previous_rent(a.property, a.as_of))
    store.save(sheet, a.property, a.as_of, records, issues)
    errors = sum(i.severity == "ERROR" for i in issues)
    print(f"loaded {len(records)} units from {sheet.path.name} as {sheet.sha256[:8]}")
    for i in sorted(issues, key=lambda i: (i.severity, i.row or 0)):
        print(f"  {i.severity:<5} {i.check:<17} {f'row {i.row}: ' if i.row else ''}{i.detail}")
    print("FAILED: release is blocked" if errors else "PASSED: ready to release")
    return 2 if errors else 0


def cmd_release(a) -> int:
    print(f"released {Store(a.db).release(a.load, a.by, a.override)}")
    return 0


def cmd_trace(a) -> int:
    rows = Store(a.db).trace(a.property, a.unit, a.field)
    for value, name, sheet, cell, raw, rule, by in rows:
        print(f"{a.unit} {a.field} = {value}")
        print(f"  from {name}, sheet '{sheet}', cell {cell}, which says '{raw}'")
        print(f"  rule: {rule}. Released by {by}.")
    if not rows:
        print("nothing released for that unit and field")
    return 0 if rows else 1


def cmd_reconcile(a) -> int:
    lines = reconcile(Store(a.db).released_rents(a.property), read_billing(a.billing, a.per_year))
    for unit, status, rent, amount in lines:
        money = ["-" if v is None else f"{v:,.2f}" for v in (rent, amount)]
        print(f"  {unit:<10} {status:<19} contracted {money[0]:>12}   billed {money[1]:>12}")
    return 0 if all(s == "matched" for _, s, *_ in lines) else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rentroll")
    parser.add_argument("--db", default="rentroll.duckdb")
    parser.add_argument("--mappings", type=Path, default=Path("mappings"))
    sub = parser.add_subparsers(required=True)

    p = sub.add_parser("propose", help="suggest which column is which")
    p.add_argument("file")
    p.add_argument("--ai", action="store_true", help="ask Claude when the rules are not enough")
    p.set_defaults(run=cmd_propose)

    p = sub.add_parser("approve", help="sign off a mapping")
    p.add_argument("fingerprint")
    p.add_argument("--by", required=True)
    p.set_defaults(run=cmd_approve)

    p = sub.add_parser("load", help="convert and check a file")
    p.add_argument("file")
    p.add_argument("--property", required=True)
    p.add_argument("--as-of", required=True, type=date.fromisoformat)
    p.set_defaults(run=cmd_load)

    p = sub.add_parser("release", help="make a load the current rent roll")
    p.add_argument("load", help="start of the load id")
    p.add_argument("--by", required=True)
    p.add_argument("--override", help="why it is being released with errors")
    p.set_defaults(run=cmd_release)

    p = sub.add_parser("trace", help="show where a figure came from")
    p.add_argument("--property", required=True)
    p.add_argument("--unit", required=True)
    p.add_argument("--field", default="annual_rent")
    p.set_defaults(run=cmd_trace)

    p = sub.add_parser("reconcile", help="compare with billing from the accounting system")
    p.add_argument("billing")
    p.add_argument("--property", required=True)
    p.add_argument("--per-year", type=int, default=4, help="billing periods a year")
    p.set_defaults(run=cmd_reconcile)

    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except (GateError, ProposalError, ValueError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
