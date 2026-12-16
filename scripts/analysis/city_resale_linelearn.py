"""Learn local trading thresholds only after the full target has been released."""

from dataclasses import dataclass
from datetime import date
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_shockproof import floor_after_shocks

ARMS = "PRVI"


@dataclass(frozen=True)
class Event:
    index: int
    side: int
    strength: int
    net: int
    loss: float


def feature(volume, signs, arm):
    s = -signs["L"]
    if not s or not volume or not volume["ready"] or (arm in "PR" and signs["X"] != s):
        return None
    v = volume["volumes"][0]
    high = (s > 0) == (arm in "PV")
    return s, v["low"] if high else -v["high"]


def event(i, c, arm):
    q = feature(c["volume"], c["forecast_sign"], arm)
    if q is None:
        return None
    s, x = q
    l = c["forecast_pct"]["L"]
    y = c["observed_pct"]
    return Event(i, s, x, s * c["observed_sign"], abs(-l / 2 - y) - abs(l - y))


def select(past, side):
    pool = [e for e in past if e.side == side]
    best = None
    rank = (0, 0, 0)
    for endpoint in sorted({e.strength for e in pool}):
        rows = [e for e in pool if e.strength >= endpoint]
        spaced: list[Event] = []
        for e in rows:
            if not spaced or e.index - spaced[-1].index >= 6:
                spaced.append(e)
        if len(spaced) < 2 or any(fsum(e.loss for e in v) > 0 for v in (rows, spaced)):
            continue
        score = (sum(e.net for e in spaced), sum(e.net for e in rows), -len(rows))
        if min(score[:2]) > 0 and score > rank:
            rank = score
            best = {
                "cut": endpoint - 1,
                "n": len(rows),
                "spaced_n": len(spaced),
                "net": score[1],
                "spaced_net": score[0],
            }
    return best


def maturity(w, cal):
    m = date.fromisoformat(w["origin"]).replace(day=1)
    return max(str(cal[add_months(m, j)][0]) for j in range(1, 7))


def replay(seq, cal):
    tape = []
    past: dict[tuple[str, str], list[Event]] = {}
    cursor = 0
    for i, w in enumerate(seq):
        while cursor < i and maturity(seq[cursor], cal) < w["issued_on"]:
            for k, c in seq[cursor]["cities"].items():
                if not c["volume"]:
                    continue
                for arm in ARMS:
                    e = event(cursor, c, arm)
                    if e:
                        past.setdefault((k, arm), []).append(e)
            cursor += 1
        cells = {}
        for k, c in w["cities"].items():
            f = {a: c["forecast_pct"][a] for a in "NL"}
            fits = {}
            for arm in ARMS:
                f[arm] = f["L"]
                q = feature(c["volume"], c["forecast_sign"], arm)
                if q is None:
                    continue
                side, x = q
                rule = select(past.get((k, arm), []), side)
                fits[arm] = {"side": side, "strength": x, "rule": rule}
                if rule and x > rule["cut"]:
                    f[arm] = -f["L"] / 2
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": {a: direction(v) for a, v in f.items()},
                "fits": fits,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {
                **{x: w[x] for x in ("origin", "reference_month", "issued_on")},
                "train_through": seq[cursor - 1]["origin"] if cursor else None,
                "cities": cells,
            }
        )
    return tape


def grid(versions, side):
    endpoints = sorted({e.strength for v in versions for e in v if e.side == side})
    return [x - 1 for x in endpoints] + [endpoints[-1] if endpoints else 0]


def paths(rows, side, cuts, n):
    gains = np.zeros((n, len(cuts)), dtype=int)
    loss = np.zeros_like(gains, dtype=float)
    for e in rows:
        if e.side == side:
            j = np.asarray(cuts) < e.strength
            gains[e.index, j] = e.net
            loss[e.index, j] = e.loss
    return gains, loss


def bound(rows, cuts, n):
    # Columns are shared across editions. The two sides never act on the same row.
    (a, x), (b, y) = [paths(rows, s, cuts[s], n) for s in (-1, 1)]
    gains = (a[:, :, None] + b[:, None, :]).reshape(n, -1)
    losses = (x[:, :, None] + y[:, None, :]).reshape(n, -1)
    total = gains.sum(axis=0)
    errors = losses.sum(axis=0)
    best = int(total.max())
    good = (
        (gains[-70:].sum(axis=0) >= 0)
        & (losses[-70:].sum(axis=0) <= 0)
        & (errors <= 0)
        & (floor_after_shocks(gains) > 0)
    )
    return {
        "to_down": int(a.sum(axis=0).max()),
        "to_up": int(b.sum(axis=0).max()),
        "net": best,
        "mae_delta_pp": float(errors[total == best].min() / n),
        "stable": int(total[good].max()) if good.any() else None,
    }, np.where(good, total, 0)


def ceiling(versions, n):
    cuts = {s: grid(versions.values(), s) for s in (-1, 1)}
    summary = {}
    valid = []
    for name, rows in versions.items():
        summary[name], net = bound(rows, cuts, n)
        valid.append(net)
    shared = np.minimum.reduce(valid)
    return {
        "side_sizes": [len(v) for v in cuts.values()],
        "editions": summary,
        "shared": int(shared.max()) if shared.any() else None,
    }
