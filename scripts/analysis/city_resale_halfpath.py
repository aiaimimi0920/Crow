"""Walk-forward directional heads with separate settlement clocks for both quarters."""

from datetime import date
from math import prod

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_deed_limit import TRAIN
from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_identity import histories
from .city_resale_modelclash import CLOCK

ARMS = "SLFBHD"


def feature_rows(w, cal):
    m = date.fromisoformat(w["reference_month"] + "-01")
    if add_months(m, -5) < min(cal):
        return {}
    keys = list(w["cities"])
    if len(keys) < 2:
        raise ValueError("no price peers")
    ticks = np.asarray(
        [prices(cal, m, k, 6, w["issued_on"]) for k in keys], dtype=np.int64
    )
    values = np.column_stack(
        [ticks[:, -1], ticks[:, 3:].prod(axis=1), ticks[:, :3].prod(axis=1)]
    )
    scale = np.array([1000, 10**9, 10**9])
    local = np.tanh(100 * np.log(values / scale) / np.sqrt([1, 3, 3]))

    def others(a):
        return (a.sum(axis=0) - a) / (len(keys) - 1)

    x = np.column_stack(
        [
            np.ones(len(keys)),
            local,
            others(np.sign(values - scale)),
            local - others(local),
        ]
    )
    return dict(zip(keys, x, strict=True))


def labels(cal, t, k, end, issued=None):
    rows = [cal[add_months(t, j)] for j in range(1, end + 1)]
    if issued and any(r["public_by_day"] >= issued for r in rows):
        raise ValueError("label not strictly public")
    ticks = [r["ticks"][k][0] for r in rows]

    def side(part):
        return direction((prod(part) - 1000 ** len(part)) * 100 / 1000 ** len(part))

    head = side(ticks[:3])
    return [head] if end == 3 else [head, side(ticks[3:]), side(ticks)]


class Head:
    def __init__(self, end):
        self.end = end
        self.xx = 12 * np.eye(10)
        self.xy = np.zeros((10, 1 if end == 3 else 3))
        self.n = self.cursor = 0

    def advance(self, history, cal, w, donors):
        m = date.fromisoformat(w["reference_month"] + "-01")
        while self.cursor < len(history):
            t, features = history[self.cursor]
            if add_months(t, self.end) >= m:
                break
            self.cursor += 1
            if not features:
                continue
            x = np.stack([features[k] for k in donors])
            y = np.asarray(
                [labels(cal, t, k, self.end, w["issued_on"]) for k in donors]
            )
            self.xx += x.T @ x / len(x)
            self.xy += x.T @ y / len(x)
            self.n += 1
        return np.linalg.solve(self.xx, self.xy) if self.n >= 36 else None


def models(rows, cal, groups):
    donors = {
        g: sorted(k for k, v in groups.items() if v in TRAIN and v != g)
        for g in ("all", *sorted(TRAIN))
    }
    if not all(donors.values()):
        raise ValueError("empty training cohort")
    history = []
    pairs = {g: (Head(3), Head(6)) for g in donors}
    result = {}
    for w, stop in zip(rows, histories(rows), strict=True):
        if w["cities"].keys() != groups.keys():
            raise ValueError("changed training panel")
        stage = {}
        for g, (front, full) in pairs.items():
            a = front.advance(history, cal, w, donors[g])
            b = full.advance(history, cal, w, donors[g])
            if full.cursor != stop or front.cursor < stop:
                raise ValueError("maturity cursor mismatch")
            stage[g] = {
                "months": [front.n, full.n],
                "beta": np.column_stack([a, b]).tolist() if b is not None else None,
            }
        result[w["origin"]] = {**{k: w[k] for k in CLOCK}, "fits": stage}
        history.append(
            (date.fromisoformat(w["origin"]).replace(day=1), feature_rows(w, cal))
        )
    return result


def decide(c, est):
    f = c["forecast_pct"]
    calls = dict.fromkeys(ARMS, f["K"])
    if est is not None:
        a, l, b, h = [direction(v) * c["forecast_sign"]["K"] < 0 for v in est]
        for k, change in zip("SLFBH", (a and b, l and b, a, b, h), strict=True):
            if change:
                calls[k] = -f["K"] / 2
        if a and b:
            calls["D"] = f["K"] / 2
    return {**project(c, {**f, **calls}), "est": est}


def replay(rows, cal, groups, fitted, main=None):
    seq = []
    first = min(fitted)
    for w in rows:
        day = w["origin"]
        stage = fitted.get(day)
        if day >= first and (not stage or any(stage[k] != w[k] for k in CLOCK)):
            raise ValueError("unmatched transfer clock")
        if main is not None and stage:
            src = main[day]["cities"]
            if any(
                src[k]["forecast_pct"][a] != c["forecast_pct"][a]
                for k, c in w["cities"].items()
                for a in "KN"
            ):
                raise ValueError("unmatched subset")
            seq.append({**w, "cities": {k: src[k] for k in w["cities"]}})
            continue
        if stage and w["cities"].keys() != groups.keys():
            raise ValueError("incomplete peer panel")
        features = feature_rows(w, cal) if stage else {}
        cells = {}
        for k, c in w["cities"].items():
            est = None
            if k in features:
                group = groups[k]
                beta = stage["fits"][group if group in TRAIN else "all"]["beta"]
                if beta is not None:
                    est = (features[k] @ np.asarray(beta)).tolist()
            cells[k] = decide(c, est)
        seq.append({**w, "cities": cells})
    return seq
