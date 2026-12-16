"""One-sided joint filtering of peer and local monthly directions."""

from datetime import date
from itertools import product

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update

STATES = tuple(product((-1, 1), repeat=2))
GRID = tuple(product((12, 36), (6, 18), (0.5, 0.75, 1.0), (0.7, 0.9), (0.7, 0.9)))
START = date(2013, 1, 1)


def transition(shift, renew, follow):
    def prob(m, x, n, y):
        market = 1 / shift if m != n else 1 - 1 / shift
        reset = follow if y == n else 1 - follow
        return market * ((x == y) * (1 - 1 / renew) + reset / renew)

    return [[prob(*a, *b) for b in STATES] for a in STATES]


def horizon(matrices, p_up, lag):
    """Value at each hidden state, integrating all future states and vote counts."""
    # At the end the score is a function of the count alone.
    v = np.broadcast_to([0.0, 0, 0, 0.5, 1, 1, 1], (*p_up.shape, 7))
    for _ in range(6):
        mixed = p_up[..., None] * v[..., 1:] + (1 - p_up[..., None]) * v[..., :-1]
        v = matrices @ mixed
    for _ in range(lag):
        v = matrices @ v
    return v[..., 0]


class Filter:
    def __init__(self, n):
        self.matrix = np.array([transition(*a[:3]) for a in GRID])
        self.local_only = np.array([a[2] == 0.5 for a in GRID])
        self.mass = np.full((n, len(GRID), 4), 1 / (4 * len(GRID)))
        self.p = np.array(
            [
                [[p if m == 1 else 1 - p, q if x == 1 else 1 - q] for m, x in STATES]
                for _, _, _, p, q in GRID
            ]
        )
        self.values = {lag: horizon(self.matrix, self.p[..., 1], lag) for lag in (1, 2)}
        self.count = 0

    def observe(self, votes):
        if self.count:
            self.mass = np.einsum("cgs,gst->cgt", self.mass, self.matrix)
        for j in (0, 1):
            y = votes[:, j, None, None]
            p = self.p[None, :, :, j]
            self.mass *= np.where(y == 0, 1, np.where(y > 0, p, 1 - p))
        self.mass /= self.mass.sum(axis=(1, 2), keepdims=True)
        self.count += 1

    def forecast(self, lag):
        values = self.mass * self.values[lag]
        selected = self.mass[:, self.local_only].sum(axis=(1, 2))
        up = values.sum(axis=(1, 2))
        local = values[:, self.local_only].sum(axis=(1, 2)) / selected
        aligned = self.mass.sum(axis=1)[:, [0, 3]]
        return np.column_stack((up, local, aligned))


def flags(j, row):
    if not j or row is None:
        return ""
    up, local, both_down, both_up = row
    full = up if j < 0 else 1 - up
    alone = local if j < 0 else 1 - local
    agree = both_up if j < 0 else both_down
    p = full > 2 / 3 + 1e-12
    b = alone > 2 / 3 + 1e-12
    yes = p, full > 0.5 + 1e-12, b, p and b, p and agree > 0.5 + 1e-12
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def votes(ticks, main, other):
    x = np.sign(np.array([ticks[k] for k in main + other]) - 1000)
    n = len(main)
    market = np.repeat(np.sign([x[n:].sum(), x[:n].sum()]), [n, len(other)])
    return np.column_stack((market, x))


def replay(g, cal, lag):
    main, other = (list(g["groups"][tag]) for tag in ("joint", "market16"))
    keys = main + other
    if len(set(keys)) != len(keys) or not main or not other:
        raise ValueError("invalid cross-panel membership")
    model = Filter(len(keys))
    next_month = START
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        while next_month <= m:
            day, ticks = cal[next_month]
            if str(day) > w["issued_on"]:
                raise ValueError("unavailable monthly observation")
            model.observe(votes(ticks, main, other))
            next_month = add_months(next_month, 1)
        scores = {}
        if i >= 19 and model.count >= 12:
            if m != add_months(next_month, -1) or set(w["cities"]) != set(keys):
                raise ValueError("misaligned forecast panel")
            scores = dict(zip(keys, model.forecast(lag).tolist(), strict=True))
        cells = {}
        for k, c in w["cities"].items():
            row = scores.get(k)
            action = flags(c["forecast_sign"]["J"], row)
            cells[k] = {**update(c, action), "regime": row}
        tape.append({**w, "cities": cells, "plans": {"months": model.count}})
    return tape
