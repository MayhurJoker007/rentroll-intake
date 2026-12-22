# rentroll-intake

Turns messy rent rolls into checked tables, where every figure can be traced back to the cell it came from.

A rent roll lists who occupies each unit in a property, what they pay and when the lease ends. Every
managing agent and system lays it out differently: "Tenant", "Occupier" or "Lessee", rent per month or
per year, a market rent column sitting next to the real one. Someone usually retypes it into a standard
sheet, and that is where the mistakes get in.

**Stack:** Python 3.12, Claude (structured outputs), Pydantic v2, DuckDB, openpyxl, pytest, GitHub Actions.

```
 xlsx / csv ──► find the table ──► propose a mapping ──► a person ──► convert ──► checks ──► release gate
                                   rules first,          approves     (code       errors     blocked, or
                                   Claude if needed      it once      only)       block      a written reason
                                                                                                 │
                                          trace any figure to its cell  ◄── current rent roll ◄──┘
                                          reconcile against invoices    ◄──
```

## What the model does

It suggests which column is which, for example that "Term to" is the lease expiry and "Break option" isn't.
Reading and converting the figures is ordinary code.

- A synonym list handles layouts it knows. Claude is only called when the rules leave a gap.
- No client values are sent. The model sees the headers and the *shape* of the data: `Harrow & Finch Ltd`
  goes as `Xxxxxx & Xxxxx Xxx`, `£63,000` as `£99,999`. There's a test for it. Headers and the sheet's
  property terms ("vacant", "per annum") are sent as they are.
- The answer is validated. Columns must exist and be used once, required fields must be there, and "unclear"
  is a valid answer that sends the question to a person.
- A person approves the mapping once. It is saved as JSON against that header layout, so next month's
  file from the same agent loads with no model call.

## Checks before release

| Check | Catches |
|---|---|
| `total_mismatch` | rows that don't add up to the file's own total |
| `rent_jump` | total rent moving more than 50% since the last release, e.g. an agent switching to monthly figures |
| `vacant_with_rent` | rent on an empty unit, often a sign the wrong rent column was picked |
| `no_units` | a file with headers and nothing under them |
| `duplicate_unit`, `missing_unit`, `missing_rent`, `lease_dates` | broken rows |
| `unreadable` | `£24,8OO` typed with letter Os. Reported, not guessed |
| `expired_lease`, `missing_lease_end`, `zero_rent`, `ignored_row`, `date_order`, `no_total` | warnings for a person to look at |

Errors block the release unless someone gives a written reason, which stays on the record. It's the same idea
as my [etl-qc-platform](https://github.com/MayhurJoker007/etl-qc-platform).

## Try it

```
pip install -e ".[dev]"
bash demo.sh
```

The demo needs no API key, because its mapping was written by hand. Some of what it prints:

```
$ rentroll trace --property "Kiln Yard" --unit "Unit 1"
Unit 1 annual_rent = 63000.00
  from kiln_yard.xlsx, sheet 'Tenancy Schedule', cell H5, which says '£63,000'
  rule: annual x 1. Released by mayhur.

$ rentroll reconcile samples/kiln_yard_invoices_q4.csv --property "Kiln Yard"
  Unit 1     matched             contracted    63,000.00   billed    63,000.00
  Unit 2     amount_mismatch     contracted    31,450.00   billed    29,450.00
  Unit 4     matched             contracted    24,800.00   billed    24,800.00
  Unit 5     not_billed          contracted    58,500.00   billed            -
  Unit 6     billed_not_on_roll  contracted            -   billed    12,000.00
```

To have Claude propose the mapping:

```
export ANTHROPIC_API_KEY=...
rentroll propose samples/kiln_yard.xlsx --ai
rentroll approve 145d4e2df8b5 --by yourname
```

`RENTROLL_MODEL` changes the model.

## Evals

`evals/` has six labelled layouts with traps in them: market rent placed before contract rent, a break date
next to the expiry, a rent with no stated period. A field left blank costs someone a minute. A field mapped
to the wrong column can end up in a report, so the two are counted separately.

```
python -m evals.run          # rules only: 20 right, 24 missed, 0 wrong
python -m evals.run --ai     # rules and Claude, side by side
```

There are only six cases, so this compares the two approaches. It isn't an accuracy figure.

## Limits

- One property per file, first sheet only, one header row.
- One currency per file. It isn't detected or converted.
- PDFs aren't read.
- Invoices are matched on unit, not on tenant name.
- All sample properties, tenants and figures are invented.

## Tests

```
pytest
```

The model is replaced by a fake client, so tests are fast and free. They cover parsing, masking, unusable model
answers, the approval step, the release gate, tracing and reconciliation.

Built with Claude Code.
