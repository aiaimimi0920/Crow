"""Assess a fresh sign switch against contemporaneous switches outside its cohort."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "NBDVLCF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])
KNOWN = {"2015-07-12", "2021-07-12"}


def clocks(seq, stage):
    out = {}
    for i, w in enumerate(seq[stage]):
        if not i and stage == "initial":
            continue
        initial = stage == "initial"
        prev = seq["revision"][i - 1] if initial else seq["initial"][i]
        m = date.fromisoformat(prev["reference_month"] + "-01")
        if not (
            prev["issued_on"] < w["issued_on"]
            and add_months(date.fromisoformat(prev["origin"]), int(initial))
            == date.fromisoformat(w["origin"])
            and str(add_months(m, int(not initial)))[:7] == w["reference_month"]
        ):
            raise ValueError("unmatched handoff dates")
        out[w["origin"]] = prev["origin"]
    return out


def action(n, old, peers):
    p = dict.fromkeys(ARMS, n)
    s = direction(n)
    if s * old != -1:
        return p, None
    before = s * sum(a for a, b in peers)
    after = s * sum(b for a, b in peers)
    support = sum(a == -s and b == s for a, b in peers)
    tests = {
        "D": True,
        "V": after < 0,
        "L": after <= before,
        "C": not (before < 0 < after),
        "F": after < 0 and support == 0,
        "B": after < 0 and after <= before,
    }
    for a, delay in tests.items():
        if delay:
            p[a] = -n / 2
    return p, {"before": before, "after": after, "switches": support}


def replay(windows, clock, book, ids, train):
    stage, seq, other = book
    mapping = clocks(seq, stage)
    if len(windows) != len(other):
        raise ValueError("missing handoff windows")
    index = {r["origin"]: r for r in other}
    rows = []
    for w in windows:
        t = w["origin"]
        now = {k: c["forecast_pct"]["N"] for k, c in w["cities"].items()}
        old = {}
        if t in mapping:
            past = index[mapping[t]]["cities"]
            old = {k: direction(c["forecast_pct"]["N"]) for k, c in past.items()}
        cells = {}
        for k, n in now.items():
            peers = [
                (old[j], direction(v))
                for j, v in now.items()
                if old and ids[j] != ids[k]
            ]
            p, votes = action(n, old.get(k, 0), peers)
            cells[k] = {**project(w["cities"][k], p), "handoff": votes}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if c.get("handoff") is not None:
                by[w["origin"]].append(c)

    def metrics(cs):
        return {a: paired(cs, a, "N") for a in ARMS[1:]}

    return {
        "switches": {t: metrics(cs) for t, cs in by.items()},
        "excluding_two": metrics(
            [c for t, cs in by.items() if t not in KNOWN for c in cs]
        ),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "VLCF":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}


def roll(ticks):
    if len(ticks) != 8:
        raise ValueError("incomplete endpoint tape")
    return [
        direction(prod(ticks[a:b]) - 1000 ** (b - a))
        for a, b in [(0, 6), (1, 6), (1, 7), (2, 7), (2, 8)]
    ]


def endpoints(joint, clock, cal, groups):
    by = defaultdict(list)
    for i, w in enumerate(joint["initial"]):
        if not i:
            continue
        t = w["origin"]
        prev = joint["revision"][i - 1]
        for k, c in w["cities"].items():
            s = c["forecast_sign"]["N"]
            if s * prev["cities"][k]["forecast_sign"]["N"] != -1:
                continue
            if i < 2:
                raise ValueError("missing earlier truth comparison")
            end = add_months(date.fromisoformat(t).replace(day=1), 6)
            values = prices(cal, end, k, 8, clock[t]["label_ready"])
            signs = roll(values)
            if signs[::2] != [
                joint["initial"][h]["cities"][k]["observed_sign"]
                for h in range(i - 2, i + 1)
            ]:
                raise ValueError("rolling label mismatch")
            by[t].append(
                {
                    "city": k,
                    "group": groups[k],
                    "side": s,
                    "signs": signs,
                    "ticks": values,
                }
            )

    def count(rows):
        return {
            "n": len(rows),
            "net": [sum(r["side"] * r["signs"][i] for r in rows) for i in range(5)],
            "changed": [
                sum(r["signs"][i - 1] != r["signs"][i] for r in rows)
                for i in range(1, 5)
            ],
        }

    return {
        "months": {k: count(v) for k, v in by.items()},
        "all": count([r for v in by.values() for r in v]),
        "other": count([r for k, v in by.items() if k not in KNOWN for r in v]),
        "rows": by,
    }
