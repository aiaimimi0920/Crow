"""Fit weighted training pools and enumerate complementary half-panels exactly."""

from functools import lru_cache
from itertools import combinations
from math import comb

import numpy as np

from .city_direction import direction
from .city_resale_twinquarter import growth
from .city_rolling import EPSILON_PP

WIDTH = 20
HALF = 10
TOTAL = comb(WIDTH, HALF)


def nearest(values):
    """Split the quota across exact ties at the tenth place."""
    cutoff = np.partition(values, -HALF, axis=1)[:, -HALF:]
    edge = cutoff.min(axis=1, keepdims=True)
    above, equal = values > edge, values == edge
    return (
        above
        + equal
        * ((HALF - above.sum(axis=1, keepdims=True)) / equal.sum(axis=1, keepdims=True))
    ) / HALF


def pools(prior):
    if len(prior) != 36:
        raise ValueError("need 36 preceding releases")
    # Keep centring in integer ticks until the final cosine.
    x = prior.T.astype(np.int64)
    x = WIDTH * x - x[:WIDTH].sum(axis=0)
    length = np.linalg.norm(x, axis=1, keepdims=True)
    unit = np.divide(x, length, out=np.zeros_like(x, dtype=float), where=length != 0)
    affinity = unit[WIDTH:] @ unit[:WIDTH].T
    near = nearest(affinity)
    return {"L": near, "F": nearest(-affinity), "A": (near + 1 / WIDTH) / 2}


class History:
    """Local sufficient statistics plus the weighted monthly market paths."""

    def __init__(self, x, y):
        # x is month x training city x (three local prices, N sign).
        self.gram = np.einsum("mci,mcj->cij", x, x).reshape(WIDTH, -1)
        self.rhs = np.einsum("mci,mc->ci", x, y)
        self.months = (
            np.concatenate((x, y[:, :, None]), axis=2).transpose(1, 0, 2).copy()
        )

    def score(self, w, test, peers):
        # Each row of w specifies a different fit. Cross terms against the
        # shared market use monthly means, not average within-city products.
        q = (w @ self.months.reshape(WIDTH, -1)).reshape(len(w), -1, 5)
        cross = q[:, :, :3].transpose(0, 2, 1) @ q
        mat = np.empty((len(w), 7, 7))
        mat[:, :4, :4] = (w @ self.gram).reshape(-1, 4, 4)
        mat[:, 4:, :4] = cross[:, :, :4]
        mat[:, :4, 4:] = cross[:, :, :4].transpose(0, 2, 1)
        mat[:, 4:, 4:] = cross[:, :, :3]
        rhs = np.column_stack((w @ self.rhs, cross[:, :, 4]))
        beta = np.linalg.solve(mat + 6 * np.eye(7), rhs[:, :, None])[:, :, 0]
        return (beta[:, :4] * test).sum(axis=1) + (
            beta[:, 4:] * (w @ peers[:, :3])
        ).sum(axis=1)


@lru_cache(maxsize=1)
def masks():
    # Exactly one member of each complementary pair contains city zero.
    fixed = np.array(list(combinations(range(1, WIDTH), HALF - 1)))
    mask = np.zeros((len(fixed), WIDTH), dtype=bool)
    mask[:, 0] = True
    mask[np.arange(len(mask))[:, None], fixed] = True
    mask.setflags(write=False)
    return mask


def contrast(keep, other, mask):
    count = int(keep.sum() + other.sum())
    pairs = len(mask)
    inside = mask[keep].sum(axis=0) + (~mask[other]).sum(axis=0)
    both = int(np.count_nonzero(keep & other))
    single = int(np.count_nonzero(keep ^ other))
    if count != 2 * both + single or inside.sum() != count * HALF:
        raise ValueError("inconsistent complementary pairs")
    return {
        "support": count,
        "both": both,
        "single": single,
        "inside": inside.tolist(),
        "delta_pp": (100 * (2 * inside - count) / pairs).tolist(),
    }


def enumerate_votes(history, test, peers, sign):
    mask = masks()
    votes = []
    for start in range(0, len(mask), 2048):
        batch = mask[start : start + 2048]
        w = np.vstack((batch, ~batch)) / HALF
        scores = history.score(w, test, peers)
        if not np.isfinite(scores).all():
            raise ValueError("invalid subset score")
        votes.append((scores * sign < -EPSILON_PP).reshape(2, -1))
    return contrast(*np.hstack(votes), mask)


def baseline():
    ids = np.arange(WIDTH)
    return np.array(
        [np.ones(WIDTH) / WIDTH, (ids % 2 == 0) / HALF, (ids % 2 == 1) / HALF]
    )


def predict(ticks, public, windows, signs, lag, reference):
    saved = []
    ys = []
    out = {}
    for i, w in enumerate(windows):
        day = w["issued_on"]
        t = w["origin"]
        m = i + 4 - lag
        if not public[m] <= day < public[m + 1]:
            raise ValueError("changed publication clock")
        while (end := len(ys) + 10) < m and public[end] < day:
            ys.append(
                [direction(growth(r)) for r in ticks[end - 5 : end + 1, :WIDTH].T]
            )
        x = np.column_stack(((ticks[m - 2 : m + 1].T - 1000) / 10, signs[i]))
        peers, test = x[:WIDTH], x[WIDTH:]
        saved.append(peers)
        if len(ys) < 36:
            continue
        old = reference[t]
        if len(ys) != old["n"] or any(d >= day for d in public[m - 36 : m]):
            raise ValueError("changed training sample")
        h = History(np.array(saved[: len(ys)]), np.array(ys))
        base = np.stack(
            [
                h.score(np.tile(weights, (len(test), 1)), test, peers)
                for weights in baseline()
            ]
        )
        if not np.allclose(base, [old["scores"][k] for k in "DLR"], rtol=0, atol=1e-10):
            raise ValueError("different full or half-panel fit")
        weights = pools(ticks[m - 36 : m])
        arms = {k: h.score(v, test, peers).tolist() for k, v in weights.items()}
        ballots = {}
        for j, (d, n) in enumerate(zip(base[0], signs[i, WIDTH:], strict=True)):
            if direction(d) * n < 0:
                ballots[str(j)] = enumerate_votes(h, test[j], peers, n)
        out[t] = {
            "n": len(ys),
            "scores": {"D": base[0].tolist(), **arms},
            "votes": ballots,
            "near_weights": weights["L"].tolist(),
        }
    if out.keys() != reference.keys():
        raise ValueError("changed decision dates")
    return out


def decide(n, record, j):
    f = dict.fromkeys("NBDLAFP", n)
    if not record or not direction(n):
        return f
    for k, scores in record["scores"].items():
        if direction(scores[j]) == -direction(n):
            f[k] = -n / 2
    if f["D"] != n:
        if record["votes"][str(j)]["support"] > TOTAL // 2:
            f["B"] = -n / 2
        if f["L"] != n:
            f["P"] = -n / 2
    return f
