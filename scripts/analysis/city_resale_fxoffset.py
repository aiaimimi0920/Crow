"""Matched domestic loan confirmation and upper bounds after removing reports."""

from collections import Counter
from itertools import combinations

import numpy as np

from .city_direction_metrics import error
from .city_resale_loanslice import evidence
from .city_resale_yearmean import update


def flags(j, local, external, credit, share):
    if not j or not local:
        return ""
    flow = credit == -j
    ratio = share == -j
    yes = (
        external and flow,
        external and ratio,
        external and flow and ratio,
        flow,
        external,
    )
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def replay(seq, streams):
    tape = []
    for i, w in enumerate(seq):
        q = w["plans"]
        e = None
        if i >= 19:
            e = evidence(streams[0], w["issued_on"])
            if (
                "skip" in q
                or e["month"] != q["month"]
                or evidence(streams[1], w["issued_on"])["month"] is not None
            ):
                raise ValueError("mismatched publication or actual retrieval")
        cells = {}
        for k, c in w["cities"].items():
            active = ""
            if e:
                j = c["forecast_sign"]["J"]
                local = (c["tick"] - 1000) * j < 0
                active = flags(j, local, "P" in c["flags"], e["c"], e["s"])
            cells[k] = update(c, active)
        tape.append({**w, "plans": {**q, "loan": e}, "cities": cells})
    return tape


def bucket(side, e):
    return 9 * int(side > 0) + 3 * (1 + side * e["c"]) + 1 + side * e["s"]


def bound(blocks, keys):
    # blocks[report][city, cell] is signed net gain. A repeated use of the
    # same report for the same city is always removed together.
    total = sum(blocks.values(), np.zeros((len(keys), 18), dtype=int))
    best = int(total.sum(axis=0).clip(min=0).sum())
    result = {"best": best, "floor": best, "omitted": [], "city": None}
    for n in range(3):
        for pair in combinations(blocks, n):
            keep = total.copy()
            for report in pair:
                keep -= blocks[report]
            rest = keep.sum(axis=0) - keep
            scores = rest.clip(min=0).sum(axis=1)
            j = int(scores.argmin())
            if scores[j] < result["floor"]:
                result.update(floor=int(scores[j]), omitted=list(pair), city=keys[j])
    return result


def audit(seq, members):
    blocks: dict[str, np.ndarray] = {}
    years: dict[str, Counter] = {}
    retained: Counter = Counter()
    first: Counter = Counter()
    seen = set()
    loss = 0.0
    for w in seq:
        q = w["plans"]
        if "month" not in q:
            continue
        report = q["month"]
        year = report[:4]
        for j, k in enumerate(members):
            c = w["cities"][k]
            if "D" not in c["flags"]:
                continue
            h = -c["forecast_sign"]["J"]
            gain = h * c["observed_sign"]
            if report not in blocks:
                blocks[report] = np.zeros((len(members), 18), dtype=int)
            blocks[report][j, bucket(h, q["loan"])] += gain
            if "P" not in c["flags"]:
                continue
            ys = years.setdefault(year, Counter())
            ys.update(n=1, gained=int(gain > 0), lost=int(gain < 0))
            if year not in ("2016", "2019"):
                retained.update(n=1, net=gain)
                loss += error(c, "P") - error(c, "J")
            if (report, k) not in seen:
                first.update(n=1, net=gain)
                seen.add((report, k))
    return {
        "years": years,
        "first": first,
        "retained": retained,
        "retained_error_sum_delta": loss,
        "bounds": bound(blocks, list(members)),
    }
