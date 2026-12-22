"""Score a proposer on the labelled layouts.

    python -m evals.run          synonym rules only
    python -m evals.run --ai     rules and Claude (needs ANTHROPIC_API_KEY, makes one call per case)

"missed" is a field left for a person. "wrong" is a field mapped to the wrong column, or units
stated wrongly, which is the expensive kind of mistake, so it is counted separately.
"""

import sys
from pathlib import Path

from rentroll.propose import ClaudeProposer, ProposalError, RulesProposer
from rentroll.reader import Row, Sheet

from .cases import CASES


def sheet(case: dict) -> Sheet:
    rows = [Row(n, case["row"]) for n in (2, 3)]
    return Sheet(Path(case["name"]), "", "eval", case["headers"], case["above"], rows)


def score(proposal, case: dict) -> tuple[int, int, int]:
    got = {c.field: c.column for c in proposal.columns}
    want = dict(case["expect"])
    for name in ("rent_basis", "area_unit"):
        want[name] = case[name]
        got[name] = getattr(proposal, name)
    right = missed = wrong = 0
    for key in want.keys() | got.keys():
        if got.get(key) == want.get(key):
            right += 1
        elif got.get(key) in (None, "unclear"):
            missed += 1
        else:
            wrong += 1
    return right, missed, wrong


def main():
    proposers = [RulesProposer()] + ([ClaudeProposer()] if "--ai" in sys.argv else [])
    for p in proposers:
        print(f"\n{p.name:<34}{'right':>6}{'missed':>8}{'wrong':>7}")
        total = [0, 0, 0]
        for case in CASES:
            try:
                result = score(p.propose(sheet(case)), case)
            except ProposalError as e:
                print(f"  {case['name']:<32}  no usable answer: {e}")
                continue
            total = [a + b for a, b in zip(total, result, strict=True)]
            print("  {:<32}{:>6}{:>8}{:>7}".format(case["name"], *result))
        print("  {:<32}{:>6}{:>8}{:>7}".format("total", *total))


if __name__ == "__main__":
    main()
