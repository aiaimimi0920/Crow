"""Hold calls fixed and perturb only the membership of the three alarm panels."""

from random import Random

import numpy as np

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_votemass import SOURCES

DRAWS = 2000


def partitions(groups, voters):
    keys = sorted(groups["donors"])
    base = [list(voters[tag]) for tag in SOURCES]
    if (
        list(map(len, base)) != [8, 8, 20]
        or sorted(k for panel in base for k in panel) != keys
        or len(set(keys)) != 36
        or not set(keys) <= set(groups["joint"])
    ):
        raise ValueError("invalid donor partition")
    rng = Random(20261215)
    design: np.ndarray = np.zeros((1 + DRAWS, 3, len(keys)), dtype=np.int16)
    for i in range(len(design)):
        order = list(range(36))
        if i:
            rng.shuffle(order)
        else:
            order = [keys.index(k) for panel in base for k in panel]
        for j, part in enumerate((order[:8], order[8:16], order[16:])):
            design[i, j, part] = 1
    return keys, design


def confirmed(size, down, up, outside):
    alarm = (2 * down > size) & (2 * up > size)
    return alarm.any(axis=1) & (~alarm | (outside < 0)).all(axis=1)


def elections(design, keys, ballots, delta, targets):
    """Row zero is the original split. Exclude the target from both electorates."""
    cols = np.array(
        [(ballots[k]["L"] < 0, ballots[k]["T"] > 0, delta[k]) for k in keys],
        dtype=np.int16,
    )
    down, up, inside = (design @ cols).transpose(2, 0, 1)
    sizes = design.sum(axis=2)
    rest = sum(delta.values()) - inside
    out = {}
    for k in targets:
        own = delta.get(k, 0)
        if k not in keys:
            out[k] = confirmed(sizes, down, up, rest - own)
        else:
            j = keys.index(k)
            member = design[:, :, j]
            out[k] = confirmed(
                sizes - member,
                down - member * cols[j, 0],
                up - member * cols[j, 1],
                rest - (1 - member) * own,
            )
    return out


def calls(f, votes):
    j = f["J"]
    if votes is None:
        return {**f, "B": j, "P": j}, None
    if not (j == f["L"] and j > 0 and f["N"] > 0):
        raise ValueError("invalid expansion")
    count = int(votes[1:].sum())
    return {
        **f,
        "B": -j / 2 if votes[0] else j,
        "P": -j / 2 if 2 * count > len(votes) - 1 else j,
    }, count


def replay(g, mass, twin, cal, lag):
    keys, design = partitions(g["groups"], mass["voters"])
    main = g["groups"]["joint"]
    tape = []
    masks = {}
    for i, (w, v, u) in enumerate(
        zip(g["windows"], mass["windows"], twin["windows"], strict=True)
    ):
        stamp = {a: w[a] for a in ("origin", "reference_month", "issued_on")}
        if any(v[k] != x or u[k] != x for k, x in stamp.items()):
            raise ValueError("different clocks")
        m = history(cal, w, lag)
        eligible = [
            k
            for k, c in v["cities"].items()
            if c["eligible"]
            and c["forecast_sign"]["N"] > 0
            and c["forecast_pct"]["J"] == c["forecast_pct"]["L"]
        ]
        if i < 19 and eligible:
            raise ValueError("premature vote")
        decisions = {}
        if eligible:
            old, new = [cal[month][1] for month in m[-2:]]
            delta = {
                k: direction(new[k] - 1000) - direction(old[k] - 1000) for k in main
            }
            ballots = {k: u["cities"][k]["forecast_sign"] for k in keys}
            decisions = elections(design, keys, ballots, delta, eligible)
        cells = {}
        for k, r in w["cities"].items():
            f = {a: v["cities"][k]["forecast_pct"][a] for a in "NLJ"}
            if f["L"] != u["cities"][k]["forecast_pct"]["L"]:
                raise ValueError("inconsistent vote")
            out, count = calls(f, decisions.get(k))
            if any(out[a] != r["forecast_pct"][a] for a in "NLJB"):
                raise ValueError("original split mismatch")
            signs = {a: direction(x) for a, x in out.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("different coverage")
            cells[k] = {
                "forecast_pct": out,
                "forecast_sign": signs,
                "support": count,
                "observed_pct": r["observed_pct"],
                "observed_sign": r["observed_sign"],
            }
            if count is not None:
                masks[w["origin"], k] = decisions[k]
        tape.append({**stamp, "cities": cells})
    return tape, masks


def position(values, smaller):
    base = float(values[0])
    draws = values[1:]
    diff = (draws - base) * (-1 if smaller else 1)
    return {
        "original": base,
        "better": int((diff > 1e-10).sum()),
        "equal": int((abs(diff) <= 1e-10).sum()),
        "quantiles": np.quantile(draws, [0, 0.025, 0.5, 0.975, 1]).tolist(),
        "draws": draws.tolist(),
    }


def distribution(seq, masks):
    gain: np.ndarray = np.zeros(DRAWS + 1, dtype=int)
    loss = np.zeros(DRAWS + 1)
    n = 0
    for w in seq:
        for k, c in w["cities"].items():
            n += 1
            if c["support"] is None:
                continue
            votes = masks[w["origin"], k]
            x, y = c["forecast_pct"]["J"], c["observed_pct"]
            gain -= votes.astype(int) * c["observed_sign"]
            loss += votes * (abs(-x / 2 - y) - abs(x - y))
    return {"net": position(gain, False), "mae_delta_pp": position(loss / n, True)}
