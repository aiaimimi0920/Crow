"""Causal mixtures of local and leave-one-city-out monthly price drifts."""

from datetime import date
from itertools import product

import numpy as np

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project

ARMS = "SDCMRF"
GRID = list(product((1, 3, 6, 12), (0.25, 1, 4)))
FIXED = GRID.index((6, 1))
RHO = 0.5 ** (1 / np.array([a for a, _ in GRID]))
NOISE = np.array([b for _, b in GRID])


class Bank:
    """Stationary AR(1) with common unknown variance per series and grid point."""

    def __init__(self):
        self.mean = 0.0
        self.variance = 1.0
        self.shape = 2.0
        self.scale = 0.25
        self.log_det = np.zeros_like(RHO)
        self.n = 0

    def append(self, x):
        prior = RHO * self.mean
        var = 1 + RHO**2 * (self.variance - 1)
        innovation = np.asarray(x)[..., None] - prior
        denom = var + NOISE
        self.mean = prior + (var / denom) * innovation
        self.variance = NOISE * var / denom
        self.scale = self.scale + 0.5 * innovation**2 / denom
        self.shape += 0.5
        self.log_det += np.log(denom)
        self.n += 1

    def forecast(self, gap):
        # Conditional covariance of a future sum = stationary covariance plus
        # the correction from the posterior uncertainty of the last state.
        if gap not in (1, 2) or not self.n:
            raise ValueError("invalid bridge or empty history")
        gain = sum(RHO**j for j in range(gap + 1, gap + 7))
        marginal = 6 * (1 + NOISE) + 2 * sum((6 - j) * RHO**j for j in range(1, 6))
        mu = gain * self.mean
        var = (marginal + (self.variance - 1) * gain**2) * self.scale / (self.shape - 1)
        logp = -0.5 * self.log_det - self.shape * np.log(self.scale)
        weights = np.exp(logp - logp.max(axis=-1, keepdims=True))
        weights /= weights.sum(axis=-1, keepdims=True)
        avg = (weights * mu).sum(axis=-1)
        spread = (weights * (var + (mu - avg[..., None]) ** 2)).sum(axis=-1)
        return avg, spread, mu[..., FIXED], var[..., FIXED]


def signals(rows, cal):
    keys = list(rows[0]["cities"])
    if len(keys) < 2:
        raise ValueError("no market peers")
    bank = Bank()
    cursor = date(2013, 1, 1)
    latest = ""
    result = {}
    for w in rows:
        ref = date.fromisoformat(w["reference_month"] + "-01")
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if ref not in (add_months(t, -1), add_months(t, -2)) or ref < add_months(
            cursor, -1
        ):
            raise ValueError("misaligned reference month")
        while cursor <= ref:
            r = cal[cursor]
            if r["public_by_day"] > w["issued_on"]:
                raise ValueError("unpublished price")
            latest = max(latest, r["public_by_day"])
            tick = np.array([r["ticks"][k][0] for k in keys])
            if not np.all(tick > 0):
                raise ValueError("invalid price")
            city = 100 * np.log(tick / 1000)
            market = (city.sum() - city) / (len(keys) - 1)
            bank.append(np.stack([market, city - market, city]))
            cursor = add_months(cursor, 1)
        if latest > w["issued_on"]:
            raise ValueError("reversed publication clock")
        if bank.n < 36:
            continue
        mu, var, fix, vfix = bank.forecast(1 if add_months(ref, 1) == t else 2)
        mean = np.stack([mu[0] + mu[1], mu[2], mu[0], mu[1], fix[0] + fix[1]])
        variance = np.stack(
            [var[0] + var[1], var[2], var[0], var[1], vfix[0] + vfix[1]]
        )
        z = mean / np.sqrt(variance)
        if not np.isfinite(z).all():
            raise ValueError("invalid drift estimate")
        for k, rating in zip(keys, z.T.tolist(), strict=True):
            result[w["issued_on"], w["reference_month"], w["origin"], k] = rating
    return result


def decide(side, rating):
    if not side or rating is None:
        return ""
    combine, city, market, residual, fixed = rating
    return "".join(
        a
        for a, x in zip(
            ARMS, (combine, combine, city, market, residual, fixed), strict=True
        )
        if side * x < (0 if a == "D" else -1)
    )


def replay(rows, table):
    seq = []
    for w in rows:
        cells = {}
        for k, c in w["cities"].items():
            idx = (w["issued_on"], w["reference_month"], w["origin"], k)
            rating = table[idx] if w["reference_month"] >= "2015-12" else None
            f = c["forecast_pct"]
            actions = decide(c["forecast_sign"]["K"], rating)
            calls = {a: -f["K"] / 2 if a in actions else f["K"] for a in ARMS}
            cells[k] = {
                **project(c, {**f, **calls}),
                "rating": rating,
                "actions": actions,
            }
        seq.append({**w, "cities": cells})
    return seq
