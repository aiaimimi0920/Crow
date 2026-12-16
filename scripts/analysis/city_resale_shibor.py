"""Three tenors of bank funding, observed strictly before each issue date."""

import csv
from bisect import bisect_left
from datetime import date, datetime, timedelta
from math import fsum
from statistics import median

from src.analysis.six_month.__main__ import ROOT

from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK
from .run_city_regime import _verified

SOURCES = "docs/analysis/six-month/CITY_RESALE_SHIBOR_SOURCES_20261216.csv"
DAILY = "docs/analysis/six-month/CITY_RESALE_SHIBOR_DAILY_20261216.csv"
HASHES = {
    SOURCES: "53d8808ec0f30d047c09e4d66507036252615b66283b4a28762d62c2cef7b003",
    DAILY: "63b64c4affaa869dce892b994906257a6987a860f2b6964cc2df65f87b98c5dc",
}


def sources():
    def records(key):
        return list(
            csv.DictReader(
                _verified(ROOT / key, HASHES[key]).decode().splitlines(), strict=True
            )
        )

    files = records(SOURCES)
    times = [datetime.fromisoformat(r["received"]) for r in files]
    if len(files) != 25 or any(d.utcoffset() != timedelta(hours=8) for d in times):
        raise ValueError("unexpected rate origin")
    prices = {}
    for r in records(DAILY):
        d = r["day"]
        if (
            d in prices
            or not "2011-01-01" <= d <= "2026-04-30"
            or str(date.fromisoformat(d)) != d
        ):
            raise ValueError("invalid funding day")
        row = [int(r[k]) for k in ("week", "quarter", "year")]
        if not all(0 < x < 1000000 for x in row):
            raise ValueError("invalid funding rate")
        prices[d] = row
    if len(prices) != 3823 or list(prices) != sorted(prices):
        raise ValueError("incomplete rate series")
    return prices, min(times).isoformat()


def change(days, prices, cutoff, delay):
    end = bisect_left(days, cutoff) - delay
    if end < 80:
        return None

    def block(n):
        part = days[n - 20 : n]
        return [
            int(2 * median(v)) for v in zip(*(prices[d] for d in part), strict=True)
        ]

    diff = [a - b for a, b in zip(block(end), block(end - 60), strict=True)]
    return {"span": [days[end - i] for i in (80, 61, 20, 1)], "twice": diff}


def actions(x, h, strong):
    short, mid, long = [u * h > 2 for u in x]
    both = mid and long
    return (
        ("P" if strong and both else "")
        + ("B" if strong and mid else "")
        + ("C" if strong and short else "")
        + ("D" if both else "")
    )


def replay(g, prior, prices, mode):
    tape = []
    days = list(prices)
    for w in g["windows"]:
        t = w["origin"]
        cutoff = t if mode == "fixed" else w["issued_on"]
        signal = change(days, prices, cutoff, 5 if mode == "delayed" else 0)
        rows = {}
        if signal:
            for k, old in prior.get(t, {}).items():
                f = w["cities"][k]["forecast_pct"]["A"]
                if f == old["P"]:
                    continue
                strong = old["D"] * f < 0
                rows[k] = {
                    "strong": strong,
                    "actions": actions(signal["twice"], 1 if f > 0 else -1, strong),
                }
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "rates": signal,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def pressure(audit):
    events = [r for r in audit["ledger"] if "P" in r["actions"]]
    result = {}
    for label, seq in (
        (
            "unrelated",
            [r for r in events if not "2014-07" <= r["origin"][:7] <= "2015-10"],
        ),
        ("later", [r for r in events if r["origin"][:7] >= "2019-10"]),
        ("outside_bj", [r for r in events if r["city"] != "北京"]),
    ):
        result[label] = {
            "n": len(seq),
            "net": sum(r["net"] for r in seq),
            "delta": fsum(r["delta"] for r in seq),
        }
    return result


def gates(z):
    for tag in z["signal"]:
        a = z["audit"][tag]
        q = z["signal"][tag]
        stress = q["pressure"] = pressure(a)
        s = z["results"][tag]["all"]["scores"]
        z["checks"]["extra_" + tag] = (
            all(
                s["P"]["hits"] > s[u]["hits"] and s["P"]["mae_pp"] <= s[u]["mae_pp"]
                for u in "BC"
            )
            and a["P"]["drop_year"] > 0
            and all(
                r["delta"] <= 0 and r["net"] >= (0 if k == "later" else 1)
                for k, r in stress.items()
            )
            and all(
                v["audit"][tag]["P"]["net"] >= 0 and v["audit"][tag]["P"]["delta"] <= 0
                for v in z["alternatives"].values()
            )
        )
