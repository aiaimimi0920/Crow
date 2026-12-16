"""Persistent within-province lag in prices, not just lagged regional credit."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired

ARMS = "PALQHCDX"
PAIRS = tuple(a + "-B" for a in ARMS) + (
    "P-N",
    "P-K",
    "P-J",
    "P-A",
    "P-L",
    "P-Q",
    "D-C",
    "X-C",
)
ORIGINAL = {"湖北", "湖南", "浙江"}


def bands(ticks):
    if len(ticks) != 6:
        raise ValueError("expected two full quarters")

    def interval(xs):
        return tuple(prod(2 * x + i for x in xs) for i in (-1, 1))

    return interval(ticks[:3]), interval(ticks[3:])


def flags(ticks):
    if len(ticks) < 2:
        return {}
    bounds = {k: bands(v) for k, v in ticks.items()}
    result = {}
    for k, (old, new) in bounds.items():
        peers = [v for j, v in bounds.items() if j != k]
        last = new[1] < min(q[1][0] for q in peers)
        both = last and old[1] < min(q[0][0] for q in peers)
        local = new[1] < old[0] and ticks[k][-1] <= 1000
        result[k] = (both, local, last)
    return result


def clocks(books, regions):
    mapping = {k: p for p, group in regions.items() for k in group}
    if (
        len(mapping) != 68
        or sum(map(len, regions.values())) != 68
        or mapping.keys() & set(HOLDOUT_CITIES)
    ):
        raise ValueError("invalid provincial membership")
    left, right = books
    if left.keys() != right.keys():
        raise ValueError("mismatched price calendars")
    keys = [set(b[min(b)]["ticks"]) for b in books]
    if keys[0] & keys[1] or keys[0] | keys[1] != mapping.keys():
        raise ValueError("invalid price panels")
    if any(
        set(v["ticks"]) != ks
        for b, ks in zip(books, keys, strict=True)
        for v in b.values()
    ):
        raise ValueError("changed price panel")
    return mapping, {k: b for b, group in zip(books, keys, strict=True) for k in group}


def snapshot(row, regions, lookup):
    m = date.fromisoformat(row["reference_month"] + "-01")
    if add_months(m, -5) < min(next(iter(lookup.values()))):
        return {}
    result = {}
    for group in regions.values():
        if len(group) > 1:
            data = {k: prices(lookup[k], m, k, 6, row["issued_on"]) for k in group}
            result.update(flags(data))
    return result


def decide(b, signals, credit):
    both, local, last = signals
    main = both and local
    enabled = {
        "P": main,
        "A": both,
        "L": local,
        "Q": last and local,
        "C": credit,
        "D": credit and both,
        "X": credit and main,
    }
    values = {a: -b / 2 if on else b for a, on in enabled.items()}
    values["H"] = b / 2 if main else b
    return values


def replay(rows, baseline, lag, regions, lookup, mapping):
    events = {(e["origin"], e["city"]): e for e in baseline}
    credit = {(e["origin"], e["city"]): e["b"] for e in lag if e["credit"][2]}
    seq, tape = [], []
    for w in rows:
        t = w["origin"]
        view = snapshot(w, regions, lookup)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            e = events.pop((t, k), None)
            if e and (e["issued"] != w["issued_on"] or e["j"] != f["J"]):
                raise ValueError("changed issue")
            b = e["forecast"]["B"] if e else f["J"]
            values = dict.fromkeys(ARMS, b)
            if b > 0 and k in view:
                loan = credit.pop((t, k), None)
                if loan is not None and loan != b:
                    raise ValueError("different loan baseline")
                values = decide(b, view[k], loan is not None)
                tape.append(
                    {
                        "origin": t,
                        "city": k,
                        "province": mapping[k],
                        "b": b,
                        "changed": "".join(a for a in ARMS if values[a] != b),
                        "truth": c["observed_sign"],
                    }
                )
            cells[k] = project(c, {**values, "B": b, **{a: f[a] for a in "NJK"}})
        seq.append({**w, "cities": cells})
    if events or credit:
        raise ValueError("unmatched opportunities")
    return seq, tape


def watch(tape):
    groups = defaultdict(list)
    for e in tape:
        groups[e["province"], e["origin"]].append(e)
    slots = hits = 0
    blind = small = Fraction()
    for group in groups.values():
        selected = [e for e in group if "A" in e["changed"]]
        if len(selected) > 1:
            raise ValueError("multiple weakest cities")
        if not selected or len(group) < 2:
            continue
        slots += 1
        hits += int(selected[0]["truth"] < 0)
        low = min(e["b"] for e in group)
        tied = [e for e in group if e["b"] == low]
        blind += Fraction(sum(e["truth"] < 0 for e in group), len(group))
        small += Fraction(sum(e["truth"] < 0 for e in tied), len(tied))
    return {
        "slots": slots,
        "hits": hits,
        "random": float(blind),
        "small": float(small),
        "passes": hits > max(blind, small),
    }


def audit(seq, tape, mapping):
    outside = [
        c for w in seq for k, c in w["cities"].items() if mapping[k] not in ORIGINAL
    ]
    watchlist = {}
    for name, batch in (
        ("all", tape),
        ("outside", [e for e in tape if e["province"] not in ORIGINAL]),
        ("loan", [e for e in tape if "C" in e["changed"]]),
    ):
        watchlist[name] = watch(batch)
        watchlist[name + "_recent"] = watch(
            [e for e in batch if e["origin"] >= seq[-70]["origin"]]
        )
    return {"outside": paired(outside, "P", "B"), "watch": watchlist}
