"""Compare annual changes in credit relative to local deposits, within scope."""

import csv
from datetime import date
from fractions import Fraction

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_bankyear as year
from .city_resale_bankbook_source import FIELDS
from .city_resale_origintrace import apply
from .run_city_regime import _verified

CSV = "docs/analysis/six-month/CITY_RESALE_BANKBOOK_SOURCES_20261216.csv"
DIGEST = "636503710b1ec6b0bef6c22a070095b940165e5378b743c8868e27a88a69d1e2"
EXTRACTOR = "scripts/analysis/city_resale_bankbook_source.py"
CODE = "71249fe3f76faad2ee43b756d5ab07f34d0a2cfdb1531d188a0060870162ab4b"


def sources(doc, prior):
    _verified(ROOT / EXTRACTOR, CODE)
    doc["code_sha256"][EXTRACTOR] = CODE
    doc["sources"][CSV] = DIGEST
    data = csv.DictReader(
        _verified(ROOT / CSV, DIGEST).decode().splitlines(), strict=True
    )
    if tuple(data.fieldnames) != FIELDS:
        raise ValueError("unexpected balance header")
    books = {"total": {"武汉": prior["武汉"]}, "household": {}, "long": {}}
    pending = {
        (k, m): v
        for k, series in prior.items()
        if k != "武汉"
        for m, v in series.items()
    }
    stamps = set()
    for r in data:
        k, m = r["city"], date.fromisoformat(r["month"] + "-01")
        original = pending.pop((k, m))
        d = date.fromisoformat(r["public_by"])
        if d != max(original[0], date.fromisoformat(r["file_day"])):
            raise ValueError("wrong release date")
        deposits, loans, home, loan, long = [int(r[a]) for a in FIELDS[2:7]]
        if not (deposits > home > 0 and loans > loan > long > 0):
            raise ValueError("invalid totals")
        stamps.add(r["extracted_at"])
        for key, a, b in (
            ("total", loans, deposits),
            ("household", loan, home),
            ("long", long, home),
        ):
            books[key].setdefault(k, {})[m] = (d, a, b)
    if pending or len(stamps) != 1:
        raise ValueError("incomplete balance book")
    return books, stamps.pop()


def votes(loans, deposits):
    def ratio(i, side):
        return Fraction(2 * loans[i] + side, 2 * deposits[i] - side)

    def trend(side):
        return ratio(0, side) * ratio(2, side) - ratio(1, -side) ** 2

    growth = int(trend(-1) > 0) - int(trend(1) < 0)
    level = int(ratio(0, -1) > ratio(1, 1)) - int(ratio(0, 1) < ratio(1, -1))
    return [growth, level, year.annual(*loans)[0], year.annual(*deposits)[0]]


def flags(v, h):
    change, level, loan, _ = v
    return (
        ("P" if change == -h else "")
        + ("B" if loan == -h else "")
        + ("C" if change == loan == -h else "")
        + ("D" if change == level == -h else "")
    )


def replay(g, cal, stage, banks, delay):
    tape = year.replay(g, cal, stage, banks, delay)
    for w, original in zip(tape, g["windows"], strict=True):
        for k, r in w["rows"].items():
            r["actions"] = ""
            if r.get("annual", {}).get("state") == "ready":
                m = date.fromisoformat(r["month"] + "-01")
                ds = [banks[k][add_months(m, -i)][2] for i in (0, 12, 24)]
                v = votes(r["annual"]["values"], ds)
                r.update(
                    deposits=ds,
                    ratio_votes=v,
                    actions=flags(v, original["cities"][k]["forecast_sign"]["A"]),
                )
            w["cities"][k] = apply(original["cities"][k], r)
    return tape


def summarize(z):
    year.summarize(z)
    for group, signal in z["signal"].items():
        for k, info in signal.get("cities", {}).items():
            rows = [
                r
                for r in z["audit"][group]["ledger"]
                if r["city"] == k and "P" in r["actions"]
            ]
            info["decomposition"] = {
                f"{a},{b}": year.outcomes(
                    [r for r in rows if r["ratio_votes"][2:] == [a, b]]
                )
                for a, b in sorted({tuple(r["ratio_votes"][2:]) for r in rows})
            }
