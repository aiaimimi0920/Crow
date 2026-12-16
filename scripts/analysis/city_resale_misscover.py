"""Hindsight ceiling for any subset of an eligible set of bullish calls."""

from collections import Counter
from datetime import date
from itertools import combinations

from src.analysis.six_month.contracts import add_months

MODES = ("P", "W", "weak", "relaxed", "available", "all")


def cover(gains):
    """Minimum interval hitting set and matching disjoint-window certificate."""
    masks: dict[str, int] = {}
    witness = []
    cuts: list[str] = []
    size = 0
    for origin, count in sorted(gains.items()):
        if count <= 0:
            raise ValueError("nonpositive opportunity count")
        month = date.fromisoformat(origin).replace(day=1)
        targets = [str(add_months(month, i))[:7] for i in range(1, 7)]
        # Earliest remaining right endpoint hits every interval that overlaps it.
        if not cuts or targets[0] > cuts[-1]:
            cuts.append(targets[-1])
            witness.append(origin)
        # One bit per city-origin, even if several cities share this window.
        block = ((1 << count) - 1) << size
        size += count
        for t in targets:
            masks[t] = masks.get(t, 0) | block
    one = max((v.bit_count() for v in masks.values()), default=0)
    two = max(
        ((a | b).bit_count() for a, b in combinations(masks.values(), 2)), default=0
    )
    return {
        "possible": size,
        "by_origin": dict(gains),
        "minimum_months": cuts,
        "disjoint_origins": witness,
        "common": sorted(t for t, v in masks.items() if v.bit_count() == size),
        "after_one": size - one,
        "after_two": size - two,
    }


def opportunities(w, c):
    if c["forecast_sign"]["L"] <= 0:
        return
    yield "all"
    if w["relaxed"] and w["relaxed"]["weak"]:
        yield "relaxed"
    if not w["report"]:
        return
    yield "available"
    if not w["report"]["weak"]:
        return
    yield "weak"
    if c["eligible"]:
        yield "W"
        if c["annual_down"]:
            yield "P"


def evaluate(seq, members, parent):
    gains: dict[str, Counter] = {key: Counter() for key in MODES}
    n: Counter[str] = Counter()
    for w in seq:
        for k in members:
            c = w["cities"][k]
            modes = set(opportunities(w, c))
            for a in "PW":
                if (a in modes) != (c["forecast_sign"][a] != c["forecast_sign"]["L"]):
                    raise ValueError("action mismatch")
            n.update(modes)
            if c["observed_sign"] < 0:
                for key in modes:
                    gains[key][w["origin"]] += 1
    for a in "PW":
        ref = parent["moves"][a]
        if (n[a], sum(gains[a].values())) != (ref["n"], ref["gained"]):
            raise ValueError("score mismatch")
    if len(seq) * len(members) != parent["n"]:
        raise ValueError("denominator drift")
    return {k: {"eligible": n[k], **cover(gains[k])} for k in MODES}
