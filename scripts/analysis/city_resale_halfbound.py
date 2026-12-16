"""Clock-safe calibration plus a separate exact fixed-scale ceiling for diagnosis."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_deed_limit import TRAIN
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_halfanchor import contrasts
from .city_resale_halfpath import feature_rows, labels
from .city_resale_identity import histories
from .city_resale_modelclash import CLOCK, align
from .city_rolling import EPSILON_PP

ARMS = "SLZWRD"


class Scale:
    def __init__(self, end):
        self.end = end
        self.n = self.xy = self.xx = 0

    def add(self, w, cal, issued, donors):
        t = date.fromisoformat(w["origin"]).replace(day=1)
        x = sum(w["cities"][k]["forecast_sign"]["K"] for k in donors)
        y = sum(sum(labels(cal, t, k, self.end, issued)[:2]) for k in donors)
        # The number of cities is constant; both sample means use the same divisor.
        self.xy += x * y
        self.xx += x * x * (self.end // 3)
        self.n += 1

    def get(self):
        if self.n < 36 or not self.xx:
            return None
        return min(1.0, max(0.0, self.xy / self.xx))


def rolling(rows, groups, cal):
    groups_by_target = {
        g: [k for k, v in groups.items() if v in TRAIN and v != g]
        for g in ("all", *sorted(TRAIN))
    }
    fits = {g: [Scale(6), Scale(3)] for g in groups_by_target}
    result = {}
    for w, stop in zip(rows, histories(rows), strict=True):
        m = date.fromisoformat(w["reference_month"] + "-01")
        stage = {}
        for g, heads in fits.items():
            for fit in heads:
                while fit.n < len(rows):
                    past = rows[fit.n]
                    t = date.fromisoformat(past["origin"]).replace(day=1)
                    if add_months(t, fit.end) >= m:
                        break
                    fit.add(past, cal, w["issued_on"], groups_by_target[g])
            if heads[0].n != stop:
                raise ValueError("invalid calibration cutoff")
            stage[g] = {
                "months": [h.n for h in heads],
                "values": [h.get() for h in heads],
            }
        result[w["origin"]] = stage
    return result


def line(side, delta, anchor):
    return Fraction(float(min(-side * delta[0], -side * delta[2]))) - Fraction(
        EPSILON_PP
    ), Fraction(float(-side * anchor))


def passes(eq, x):
    return x is not None and eq[0] + eq[1] * Fraction(x) > 0


def signals(w, cal, groups, fitted, scales):
    if any(w[k] != fitted[k] for k in CLOCK) or groups.keys() != w["cities"].keys():
        raise ValueError("calibration clock mismatch")
    x = feature_rows(w, cal)
    if not x:
        return {}
    keys = sorted(x)
    matrix = np.stack([x[k] for k in keys])
    signs = np.array([w["cities"][k]["forecast_sign"]["K"] for k in keys])
    out = {}
    for g, v in fitted["fits"].items():
        if v["beta"] is None:
            continue
        scores, delta, anchors = contrasts(matrix, signs, np.asarray(v["beta"]))
        for i, k in enumerate(keys):
            if (groups[k] if groups[k] in TRAIN else "all") != g:
                continue
            s = int(signs[i])
            if not s or any(direction(scores[i][j]) != -s for j in (0, 2)):
                continue
            eq = line(s, delta[i], anchors[i])
            levels = (*scales[g]["values"], 0, 1)
            picks = "R" + "".join(
                a for a, value in zip("SLZW", levels, strict=True) if passes(eq, value)
            )
            out[k] = (eq, picks)
    return out


def replay(rows, cal, groups, fitted, scales, main):
    seq = []
    for w in rows:
        day = w["origin"]
        if main is not None and day >= min(main):
            align(w, main[day])
            cs = {k: main[day]["cities"][k] for k in w["cities"]}
            if any(
                cs[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "KN"
            ):
                raise ValueError("unmatched subset")
        else:
            local = (
                signals(w, cal, groups, fitted[day], scales[day])
                if main is None
                else {}
            )
            cs = {}
            for k, c in w["cities"].items():
                eq, picks = local.get(k, (None, ""))
                f = c["forecast_pct"]
                offers = dict.fromkeys(ARMS, f["K"])
                offers.update(dict.fromkeys(picks, -f["K"] / 2))
                if "S" in picks:
                    offers["D"] = f["K"] / 2
                cs[k] = {**project(c, {**f, **offers}), "line": eq, "picks": picks}
        seq.append({**w, "cities": cs})
    return seq


def frontier(items):
    # For p + q*x > 0 remove exits AT a tie and add entrants only AFTER it.
    events = defaultdict(list)
    events[Fraction(0)] = []
    events[Fraction(1)] = []
    active = set()
    for i, ((p, q), _, _) in enumerate(items):
        if p > 0:
            active.add(i)
        if q and -p / q >= 0:
            events[-p / q].append((i, q > 0))
    best = {"unit": 0, "unit_mae": 0, "unbounded": 0, "unbounded_mae": 0}

    def record(unit):
        net = sum(items[i][1] for i in active)
        if net <= 0:
            return
        ok = fsum(items[i][2] for i in active) <= 0
        for key in ("unit", "unbounded") if unit else ("unbounded",):
            best[key] = max(best[key], net)
            if ok:
                best[key + "_mae"] = max(best[key + "_mae"], net)

    for x, changes in sorted(events.items()):
        active.difference_update(i for i, enter in changes if not enter)
        record(x <= 1)
        active.update(i for i, enter in changes if enter)
        record(x < 1)
    return best


def ceiling(items):
    groups = {
        key: frontier([row for row in items if sign(row[0][1]) == s])
        for s, key in ((1, "opposed"), (0, "flat"), (-1, "aligned"))
    }
    return {
        **frontier(items),
        "separate": sum(v["unbounded"] for v in groups.values()),
        "groups": groups,
    }


def sign(x):
    return int(x > 0) - int(x < 0)
