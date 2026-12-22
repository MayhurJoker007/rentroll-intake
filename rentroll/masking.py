"""Describe a file to a model without sending it any client values.

Headers go as they are. Everything else goes as a shape: "Acme Foods Ltd" becomes "Xxxx Xxxxx Xxx"
and "24,500.00" becomes "99,999.00". Words from a short property vocabulary are kept, because
"Vacant" or "per annum" is exactly what the model needs to see.
"""

import re
from datetime import date, datetime

from .reader import Sheet, is_blank

VOCABULARY = set(
    """vacant void let occupied available rent rental passing contracted per annum pa pcm month
    monthly year yearly annual quarter quarterly pq sq ft sqft sqm m2 metres feet area nia gia gbp
    eur usd zar all figures in and of the unit suite floor ground first second lease tenancy
    schedule roll as at total""".split()
)


def mask(value) -> str:
    if is_blank(value):
        return ""
    if isinstance(value, (date, datetime)):
        return "<date>"

    def word(m: re.Match) -> str:
        w = m.group()
        if w.lower() in VOCABULARY:
            return w
        return "".join("X" if ch.isupper() else "x" for ch in w)

    # [^\W\d_] is any letter in any alphabet, so accented names are masked too
    return re.sub(r"\d", "9", re.sub(r"[^\W\d_]+", word, str(value)))


def describe(sheet: Sheet, samples: int = 4) -> dict:
    columns = []
    for i, header in enumerate(sheet.headers):
        values = [r.values[i] for r in sheet.rows]
        filled = [v for v in values if not is_blank(v)]
        columns.append(
            {
                "column": i,
                "header": header,
                "filled": f"{len(filled)}/{len(values)}",
                "distinct": len({str(v) for v in filled}),
                "shapes": list(dict.fromkeys(mask(v) for v in filled))[:samples],
            }
        )
    return {"text_above_table": [mask(p) for p in sheet.preamble], "columns": columns}
