"""Compare cross-panel disagreement with votes from identical price windows."""

from collections import Counter
from math import prod

from .city_resale_bankyear import outcomes
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def sign(x):
    return int(x > 0) - int(x < 0)


def majority(counts):
    down, flat, up = counts
    return int(up > down + flat) - int(down > up + flat)


def ballot(prices, forecast):
    return {
        "M": sign(prices[-1] - 1000),
        "Q": sign(prod(prices) - 1000**3),
        "N": forecast["N"],
        "A": forecast["A"],
    }


def decision(h, local, other):
    opposite = local["M"] == other["M"] == -h
    slow = local["Q"] == other["Q"] == h

    def split(k):
        return local[k] == -h and other[k] == h

    return (
        ("P" if opposite and slow else "")
        + ("B" if opposite else "")
        + ("C" if split("M") else "")
        + ("D" if split("Q") else "")
    ), split("A")


def poll(groups, votes, reference):
    summary = {}
    verdict = []
    for group in groups:
        count = {
            arm: [sum(votes[k][arm] == s for k in group) for s in (-1, 0, 1)]
            for arm in "MQNA"
        }
        summary[str(len(group))] = count
        verdict.append({arm: majority(v) for arm, v in count.items()})
    rows = {}
    for i, group in enumerate(groups):
        for k in group:
            v = votes[k]
            if v["A"] and v["M"] == v["A"]:
                flags, prior = decision(v["A"], verdict[i], verdict[1 - i])
                rows[k] = {"actions": flags, "reference": reference, "prior": prior}
    summary["changes"] = {
        k: [v[a] for a in "QNA"]
        for k, v in votes.items()
        if not v["Q"] == v["N"] == v["A"]
    }
    return summary, rows


def replay(g, cal, stage):
    groups = [g["groups"][key] for key in ("joint", "market16")]
    panel = set().union(*groups)
    if list(map(len, groups)) != [52, 16] or len(panel) != 68:
        raise ValueError("unmatched groups")
    tape = []
    counts = {}
    for i, w in enumerate(g["windows"]):
        days = history(cal, w, 2 if stage == "initial" else 1)
        rows = {}
        if i >= 19:
            if w["cities"].keys() != panel:
                raise ValueError("incomplete voting panel")
            votes = {
                k: ballot([cal[d][1][k] for d in days], c["forecast_sign"])
                for k, c in w["cities"].items()
            }
            m = w["reference_month"]
            counts[m], rows = poll(groups, votes, m)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, counts


def summarize(rows):
    by_month = Counter()
    for r in rows:
        by_month[r["reference"]] += r["net"]
    return {
        "monthly_net": dict(by_month),
        "balance": [sum(sign(v) == s for v in by_month.values()) for s in (1, -1, 0)],
        "outside": outcomes(
            [
                r
                for r in rows
                if not (
                    "2013-10" <= r["reference"] <= "2014-08"
                    or "2014-11" <= r["reference"] <= "2015-09"
                )
            ]
        ),
        "later": outcomes([r for r in rows if r["origin"] >= "2023-03"]),
    }
