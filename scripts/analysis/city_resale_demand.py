"""Check price turns against contemporaneous national demand and inventory."""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = "NBDLFCVA"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
FIELDS = (
    "deposit_yoy_tenths",
    "mortgage_yoy_tenths",
    "residential_yoy_tenths",
    "unsold_yoy_tenths",
)


def confirm(row):
    def compare(value, threshold):
        if value is None or threshold is None:
            return 0
        return int(value > threshold + 1) - int(value < threshold - 1)

    def agree(a, b):
        return a if a == b else 0

    d, m, s, u = [row[k] if row is not None else None for k in FIELDS]
    funds = agree(compare(d, u), compare(m, u))
    sales = compare(s, u)
    levels = [direction(v) if v is not None else 0 for v in (d, m, s)]
    return {
        "B": agree(funds, sales),
        "L": sales,
        "F": funds,
        "C": agree(agree(*levels[:2]), levels[2]),
    }


def monthly(w, path, records):
    record = latest(records, w["origin"], w["issued_on"])
    return {
        "reference": w["reference_month"],
        "issued_on": w["issued_on"],
        "source": None
        if record is None
        else {
            k: record[k]
            for k in (
                "observation_month",
                "public_by_day",
                "input_available_at",
                "source_url",
                *FIELDS,
            )
        },
        "votes": confirm(record),
        "turn": path["alerts"]["B"],
        "standing": path["alerts"]["C"],
    }


def calls(n, raw, other, info):
    p = dict.fromkeys(ARMS, n)
    side = direction(n)
    if not side or raw != side:
        return p
    if info["turn"] == -side:
        p["D"] = -n / 2
        for arm, v in {**info["votes"], "V": other}.items():
            if v == -side:
                p[arm] = -n / 2
    if info["standing"] == info["votes"]["B"] == -side:
        p["A"] = -n / 2
    return p


def replay(windows, clock, book, ids, train):
    cal, signals = book
    rows = []
    for w in windows:
        t = w["origin"]
        info = signals[t]
        m = date.fromisoformat(info["reference"] + "-01")
        if (
            info["issued_on"] != clock[t]["issued_on"]
            or info["reference"] != clock[t]["reference_month"]
        ):
            raise ValueError("unmatched demand signal")
        counts = Counter()
        for k, c in w["cities"].items():
            counts[ids[k]] += direction(c["forecast_pct"]["N"])
        total = sum(counts.values())
        cells = {}
        for k, c in w["cities"].items():
            ticks = prices(cal, m, k, 3, info["issued_on"])
            raw = direction(prod(ticks) - 10**9)
            votes = direction(total - counts[ids[k]])
            p = calls(c["forecast_pct"]["N"], raw, votes, info)
            cells[k] = {**project(c, p), "info": info}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    events = {}
    keep = []
    for w in rows:
        cs = list(w["cities"].values())
        # The first 19 primary-only origins have no market call.
        info = cs[0].get("info")
        if not info:
            keep.extend(cs)
            continue
        if info["reference"] != "2023-03":
            keep.extend(cs)
        if info["turn"]:
            events[w["origin"]] = {
                "reference": info["reference"],
                "D-N": paired(cs, "D", "N"),
                "B-D": paired(cs, "B", "D"),
                "B-N": paired(cs, "B", "N"),
                "V-N": paired(cs, "V", "N"),
            }
    if not keep:
        return {}
    return {
        "events": events,
        "without_known": {arm: paired(keep, arm, "N") for arm in "BDVA"},
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "LFCVA":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    checks["without_known"] = g["audit"]["without_known"]["B"]["net"] > 0
    return {}
