import json
import shutil
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals.cases import CASES
from evals.run import score
from evals.run import sheet as eval_sheet
from rentroll import checks, cli, mapping
from rentroll.mapping import Mapping, Proposal, problems
from rentroll.masking import mask
from rentroll.propose import ClaudeProposer, ProposalError, RulesProposer, propose
from rentroll.reader import read
from rentroll.reconcile import read_billing, reconcile
from rentroll.store import GateError, Store
from rentroll.transform import convert, date_order, money

SAMPLES = Path(__file__).parent.parent / "samples"
KILN, BROKEN = SAMPLES / "kiln_yard.xlsx", SAMPLES / "kiln_yard_december_broken.xlsx"
MILL = SAMPLES / "mill_street_export.csv"


def proposal(columns: dict, basis="annual", unit="sqft") -> Proposal:
    return Proposal(
        columns=[{"field": f, "column": c, "sure": True, "reason": "test"} for f, c in columns.items()],
        rent_basis=basis,
        area_unit=unit,
    )


# Written by hand for the tests. It is not a recording of a model's answer.
KILN_PROPOSAL = proposal(
    {"unit": 0, "tenant": 1, "lease_start": 2, "lease_end": 4, "area": 5, "rent": 7}
)


class FakeClient:
    """Stands in for the Anthropic client and keeps what it was sent."""

    def __init__(self, answer, stop_reason="end_turn"):
        self.answer, self.stop_reason, self.sent = answer, stop_reason, []
        self.messages = SimpleNamespace(parse=self._parse)

    def _parse(self, **kwargs):
        self.sent.append(kwargs)
        return SimpleNamespace(stop_reason=self.stop_reason, parsed_output=self.answer)


def approved(path, prop) -> Mapping:
    s = read(path)
    return Mapping(fingerprint=s.fingerprint, headers=s.headers, proposal=prop, proposed_by="t", approved_by="t")


def test_reader_finds_table_under_title_rows():
    s = read(KILN)
    assert s.headers[0] == "Demise"
    assert [r.number for r in s.rows] == [5, 6, 7, 8, 9]
    assert [r.number for r in s.totals] == [11]


@pytest.mark.parametrize(
    "raw, expected",
    [("£24,500.00", "24500.00"), ("(1,200)", "-1200"), ("24 500,50", "24500.50"), ("1.234,5", "1234.5"),
     ("R 950", "950"), (1850.5, "1850.5"), ("800 GBP", "800"), ("-£500", "-500")],
)  # fmt: skip
def test_money(raw, expected):
    assert money(raw) == Decimal(expected)


@pytest.mark.parametrize("raw", ["£24,8OO", "12,34,56", "1.234", float("nan"), "tbc", "1,2345", "10-12", ""])
def test_money_refuses_to_guess(raw):
    with pytest.raises(ValueError):
        money(raw)


HEADERS = ["Unit", "Tenant", "Lease End", "Annual Rent"]


def write_csv(path, rows, sep=",", encoding="utf-8"):
    path.write_bytes("\r\n".join(sep.join(r) for r in rows).encode(encoding))
    return path


def test_tenant_with_total_in_its_name_is_not_a_total_row(tmp_path):
    rows = [["Tenant", "Unit", "Lease End", "Annual Rent"], ["Total Fitness Ltd", "9", "31/01/2029", "900"]]
    s = read(write_csv(tmp_path / "a.csv", rows))
    assert (len(s.rows), len(s.totals)) == (1, 0)


@pytest.mark.parametrize("sep, encoding", [(";", "utf-8"), ("\t", "utf-8"), (",", "cp1252")])
def test_csv_separators_and_windows_encoding(tmp_path, sep, encoding):
    s = read(write_csv(tmp_path / "a.csv", [HEADERS, ["1", "Café Ltd", "31/01/2029", "900"]], sep, encoding))
    assert s.headers == HEADERS and s.rows[0].values[1] == "Café Ltd"


def test_subtotals_are_not_used_as_the_total(tmp_path):
    rows = [HEADERS, ["1", "A", "31/01/2029", "900"], ["2", "B", "31/01/2029", "100"], ["Subtotal", "", "", "100"]]
    path = write_csv(tmp_path / "a.csv", rows)
    _, issues = convert(read(path), approved(path, RulesProposer().propose(read(path))))
    assert [i.check for i in issues] == ["no_total"]


def test_empty_rent_roll_is_blocked():
    assert [i.check for i in checks.run([], date(2026, 9, 30))] == ["no_units"]


def test_date_order_comes_from_the_whole_file():
    assert date_order(["02/01/2024", "01/31/2029"]) == ("mdy", True)
    assert date_order(["02/01/2024", "31/01/2029"]) == ("dmy", True)
    assert date_order(["02/01/2024", "03/04/2029"]) == ("dmy", False)


def test_rules_handle_known_headers_without_calling_the_model():
    client = FakeClient(None)
    p, by = propose(read(MILL), ClaudeProposer(client))
    assert (by, p.rent_basis, p.area_unit) == ("rules", "monthly", "sqm")
    assert client.sent == []


def test_unknown_headers_go_to_the_model():
    assert problems(RulesProposer().propose(read(KILN)), read(KILN).headers)
    p, by = propose(read(KILN), ClaudeProposer(FakeClient(KILN_PROPOSAL), model="m"))
    assert (p, by) == (KILN_PROPOSAL, "claude (m)")


def test_no_client_values_are_sent_to_the_model():
    client = FakeClient(KILN_PROPOSAL)
    ClaudeProposer(client).propose(read(KILN))
    sent = json.dumps(client.sent[0]["messages"])
    for secret in ["Harrow", "Finch", "Kiln", "Bramble", "63,000", "71400", "2032"]:
        assert secret not in sent
    assert "Passing rent pa" in sent and "Vacant" in sent


def test_mask():
    assert mask("Acme Foods Ltd") == "Xxxx Xxxxx Xxx"
    assert mask("£24,500 per annum") == "£99,999 per annum"
    assert mask("Café Zoë") == "Xxxx Xxx"


@pytest.mark.parametrize("answer, stop", [(None, "refusal"), (KILN_PROPOSAL, "max_tokens")])
def test_unusable_model_answers_are_refused(answer, stop):
    with pytest.raises(ProposalError):
        ClaudeProposer(FakeClient(answer, stop)).propose(read(KILN))


def test_bad_proposals_are_caught():
    headers = ["a", "b", "c"]
    found = " ".join(problems(proposal({"unit": 0, "tenant": 0, "rent": 9}, basis="unclear"), headers))
    for part in ["column 9 does not exist", "more than one field", "lease_end: required", "basis is unclear"]:
        assert part in found


def test_convert_keeps_units_and_origins():
    records, issues = convert(read(MILL), approved(MILL, RulesProposer().propose(read(MILL))))
    first = records[0]
    assert first.annual_rent == Decimal("49800.00")
    assert (first.lease_start, first.lease_end) == (date(2024, 2, 1), date(2029, 1, 31))
    assert (first.origins["annual_rent"].cell, first.origins["annual_rent"].raw) == ("F2", "4,150.00")
    assert records[2].vacant and issues == []


def test_wrong_rent_column_fails_the_total_or_vacancy_check(tmp_path):
    """If a person approves the ERV column by mistake, the vacant unit gives it away."""
    wrong = proposal({"unit": 0, "tenant": 1, "lease_end": 4, "rent": 6})
    records, _ = convert(read(KILN), approved(KILN, wrong))
    assert "vacant_with_rent" in {i.check for i in checks.run(records, date(2026, 9, 30))}


@pytest.fixture
def run(tmp_path):
    folder = tmp_path / "mappings"
    mapping.save(folder, approved(KILN, KILN_PROPOSAL))

    def go(*args):
        return cli.main(["--db", str(tmp_path / "t.duckdb"), "--mappings", str(folder), *args])

    go.db, go.folder, go.tmp = tmp_path / "t.duckdb", folder, tmp_path
    return go


def load(run, path, as_of):
    return run("load", str(path), "--property", "Kiln Yard", "--as-of", as_of)


def test_load_needs_an_approved_mapping(run, capsys):
    assert run("propose", str(MILL)) == 0
    assert run("load", str(MILL), "--property", "Mill", "--as-of", "2026-09-30") == 1
    assert run("approve", read(MILL).fingerprint, "--by", "mayhur") == 0
    assert run("load", str(MILL), "--property", "Mill", "--as-of", "2026-09-30") == 0


def test_release_trace_and_reconcile(run, capsys):
    assert load(run, KILN, "2026-09-30") == 0
    assert load(run, KILN, "2026-09-30") == 0  # same file again changes nothing
    assert "already loaded" in capsys.readouterr().out
    assert run("trace", "--property", "Kiln Yard", "--unit", "Unit 1") == 1  # not released yet
    assert run("release", read(KILN).sha256[:8], "--by", "mayhur") == 0
    capsys.readouterr()
    assert run("trace", "--property", "Kiln Yard", "--unit", "unit 1") == 0
    out = capsys.readouterr().out
    assert "63000.00" in out and "cell H5" in out and "'£63,000'" in out

    lines = reconcile(
        Store(run.db).released_rents("Kiln Yard"), read_billing(SAMPLES / "kiln_yard_invoices_q4.csv", 4)
    )
    assert {u: s for u, s, *_ in lines} == {
        "Unit 1": "matched",
        "Unit 2": "amount_mismatch",
        "Unit 4": "matched",
        "Unit 5": "not_billed",
        "Unit 6": "billed_not_on_roll",
    }


def test_errors_block_release_until_someone_says_why(run, capsys):
    assert load(run, BROKEN, "2026-12-31") == 2
    out = capsys.readouterr().out
    for check in ["duplicate_unit", "vacant_with_rent", "unreadable", "total_mismatch"]:
        assert check in out
    sha = read(BROKEN).sha256[:8]
    assert run("release", sha, "--by", "mayhur") == 1
    assert run("release", sha, "--by", "mayhur", "--override", "  ") == 1
    assert run("release", sha, "--by", "mayhur", "--override", "agent confirmed by phone") == 0


def test_rent_basis_change_is_caught(run, capsys):
    """Same headers, but the agent switched to monthly figures: x12 out, and the total still adds up."""
    from openpyxl import load_workbook

    load(run, KILN, "2026-09-30")
    run("release", read(KILN).sha256[:8], "--by", "mayhur")
    path = run.tmp / "october.xlsx"
    shutil.copy(KILN, path)
    wb = load_workbook(path)
    for row in (5, 6, 8, 9, 11):
        cell = wb.active.cell(row, 8)
        cell.value = money(cell.value) / 12
    wb.save(path)
    capsys.readouterr()
    assert load(run, path, "2026-10-31") == 2
    assert "rent_jump" in capsys.readouterr().out


def test_release_needs_one_match(run):
    with pytest.raises(GateError):
        Store(run.db).release("ffff", "mayhur")


def test_rules_never_choose_a_wrong_column_in_the_evals():
    for case in CASES:
        assert score(RulesProposer().propose(eval_sheet(case)), case)[2] == 0, case["name"]
