"""Evaluate the follow-through of earlier turning cities, excluding the subject."""

from collections import Counter, defaultdict
from datetime import date
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_pmi_once import prices
from .city_resale_springprint import events
from .city_reversal_metrics import paired

CONTROLS = "HFPMCD"
PAIRS = (
    tuple("S-" + k for k in "AN" + CONTROLS)
    + tuple(k + "-A" for k in CONTROLS)
    + ("J-W", "W-A", "J-A")
)


def trend(ticks):
    change = prod(ticks) - 1000 ** len(ticks)
    return int(change > 0) - int(change < 0)


def turn(ticks, j):
    side = trend(ticks[j : j + 1])
    return side if side and trend(ticks[j - 3 : j]) == -side else 0


def earlier(ticks, side):
    for j in (3, 4, 5):
        if turn(ticks, j) == side:
            return 6 - j, side * trend(ticks[j + 1 :]), side * trend(ticks[-1:])
    return None


def tally(votes):
    return [len(votes), votes.count(1), votes.count(-1)]


def ballot(tapes, k):
    side = turn(tapes[k], 6)
    if not side:
        return None
    other = [v for j, v in tapes.items() if j != k]
    group = [item for v in other if (item := earlier(v, side))]
    last = [side * trend(v[-1:]) for v in other]
    both = [
        s if s == side * trend(v[-2:-1]) else 0
        for s, v in zip(last, other, strict=True)
    ]
    return {
        "side": side,
        "S": tally([g[1] for g in group]),
        "C": tally([g[2] for g in group]),
        "M": tally(last),
        "D": tally(both),
        "ages": [sum(g[0] == j for g in group) for j in (1, 2, 3)],
    }


def signals(row, book):
    m = date.fromisoformat(row["reference_month"] + "-01")
    start = min(book)
    if (m.year - start.year) * 12 + m.month - start.month < 6:
        return {}
    tapes = {k: prices(book, m, k, 7, row["issued_on"]) for k in row["cities"]}
    return {k: ballot(tapes, k) for k in tapes}


def vote(counts):
    n, yes, no = counts
    return int(2 * yes > n) - int(2 * no > n)


def choose(a, w, signal):
    out = dict.fromkeys("S" + CONTROLS, a)
    out.update(W=w, J=w)
    if not signal or not direction(a):
        return out
    side = signal["side"]
    calls = {"P": 1}
    if signal["S"][0] >= 3:
        calls.update({j: vote(signal[j]) for j in "SCMD"})
        calls.update(H=max(0, calls["S"]), F=min(0, calls["S"]))
    for j, s in calls.items():
        if side * s * direction(a) < 0:
            out[j] = -a / 2
    if w == a:
        out["J"] = out["S"]
    return out


def replay(rows, signal):
    out = []
    for w in rows:
        t = w["origin"]
        cs = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            evidence = signal[t][k] if signal.get(t) else None
            cs[k] = {
                **project(c, {**f, **choose(f["A"], f["W"], evidence)}),
                "relay": evidence,
            }
        out.append({**w, "cities": cs})
    return out


def stress(rows):
    tape = events(rows)
    years = Counter()
    values = Counter()
    for _, m, _, t, gain, _ in tape:
        years[m[:4]] += gain
        values[t] += gain
    net = sum(years.values())
    series = [values[w["origin"]] for w in rows]
    return {
        "ledger": tape,
        "outside": net - years["2023"],
        "drop_year": net - max([0, *years.values()]),
        "drop12": net
        - max([0] + [sum(series[i : i + 12]) for i in range(len(series) - 11)]),
        "years": dict(years),
    }


def audit(rows):
    groups = defaultdict(list)
    evidence = []
    for w in rows:
        for k, c in w["cities"].items():
            v = c["relay"]
            if not v:
                continue
            f = c["forecast_sign"]
            side = v["side"]
            agree = f["A"] * side
            verdict = vote(v["S"]) if v["S"][0] >= 3 else None
            evidence.append([w["reference_month"], k, agree, v])
            groups[f"{side}/{agree}/{verdict}"].append(c)
            if f["S"] != f["M"]:
                groups["only_S" if f["S"] != f["A"] else "only_M"].append(c)
            if w["reference_month"] == "2023-02" and side == 1:
                groups["feb23"].append(c)
    return {
        **stress(rows),
        "votes": evidence,
        "groups": {
            key: {
                "S": paired(cs, "S", "A"),
                "M": paired(cs, "M", "A"),
                "P": paired(cs, "P", "A"),
                "followed": sum(c["relay"]["side"] == c["observed_sign"] for c in cs),
            }
            for key, cs in groups.items()
        },
    }


def evaluate(rows, prior):
    z = {}
    for tag, seq in (("all", rows), ("recent", rows[-70:])):
        summary = summarize(seq, PAIRS)
        if any(summary["scores"][j] != prior[tag]["scores"][j] for j in "NAW"):
            raise ValueError("unmatched prior forecast")
        z[tag] = {**summary, "audit": audit(seq)}
    return z


def accepted(result):
    for period in ("all", "recent"):
        z = result[period]
        for pair in ("S-A", "S-N", "J-W"):
            if z["pairs"][pair]["net"] <= 0 or z["pairs"][pair]["mae_delta_pp"] > 1e-10:
                return False
    full = result["all"]
    return (
        min(full["pairs"]["S-" + k]["net"] for k in CONTROLS) > 0
        and min(full["audit"][k] for k in ("outside", "drop_year", "drop12")) > 0
        and result["unique"]["net"] > 0
        and min(v["S-A"]["hit_delta_pp"][0] for v in full["intervals"].values()) > 0
    )
