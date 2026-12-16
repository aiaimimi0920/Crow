"""Same-day unsecured interbank minus government yields at matched maturities."""

import json
from collections import Counter
from datetime import date
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_shibor import change, sources
from .city_resale_shifront import outside
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified

BOND = "city-bond-source-20261213-v1.json"
SHA = "aef2fd6cd4abfd8ddbb79ff5e31d59b42665e0f0e842196a68b707884836e1e1"


def combine(rates, bonds):
    result = {}
    for d in sorted(rates.keys() & bonds.keys()):
        bank = rates[d][1:]
        safe = [100 * bonds[d][i] for i in (0, 2)]
        result[d] = bank + safe + [a - b for a, b in zip(bank, safe, strict=True)]
    return result


def funding(doc):
    rates, stamp = sources()
    if doc["inputs"][BOND] != SHA:
        raise ValueError("unmatched government yields")
    b = json.loads(_verified(OUTPUT_ROOT / BOND, SHA))
    if b["terms"][:3] != ["3月", "6月", "1年"] or b["unit"] != "bp":
        raise ValueError("wrong terms or units")
    return combine(rates, b["rates"]), min(stamp, b["input_available_at"])


def flags(values, h):
    bank, safe, spread = [
        min(a * h, b * h) > limit
        for (a, b), limit in zip(
            (values[:2], values[2:4], values[4:]), (2, 200, 202), strict=True
        )
    ]
    return (
        ("P" if bank and spread else "")
        + ("B" if spread else "")
        + ("C" if bank else "")
        + ("D" if safe else "")
    )


def replay(g, cal, stage, quotes, delay):
    days = list(quotes)
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        issue = w["issued_on"]
        signal = change(days, quotes, issue, delay)
        if signal:
            age = (
                date.fromisoformat(issue) - date.fromisoformat(signal["span"][-1])
            ).days
            if age <= 0:
                raise ValueError("future quote")
            if age > 14:
                signal = None
        rows = {}
        if signal:
            for k, c in w["cities"].items():
                h = c["forecast_sign"]["A"]
                tick = cal[m][1][k] - 1000
                if tick * h < 0:
                    rows[k] = {"actions": flags(signal["twice"], h), "local_tick": tick}
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "rates": signal,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def summarize(z):
    for group, signal in z["signal"].items():
        rows = z["audit"][group]["ledger"]
        by_month = Counter()
        for r in rows:
            by_month[r["origin"], r["h"]] += r["net"]
        signal["local_only"] = {
            "n": len(rows),
            "net": sum(by_month.values()),
            "hindsight_only": sum(max(v, 0) for v in by_month.values()),
        }
        used = [r for r in rows if outside(r) and "P" in r["actions"]]
        signal["drop_discovery"] = {
            "n": len(used),
            "net": sum(r["net"] for r in used),
            "delta": fsum(r["delta"] for r in used),
        }
