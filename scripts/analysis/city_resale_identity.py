"""Walk-forward test of identity information beyond local and market direction."""

from collections import defaultdict
from datetime import date
from math import fsum

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP

ARMS = "NBDFLQC"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + ("B-D", "B-F", "B-L", "B-Q")
FITS = "BDFLQ"
MIN_HISTORY = 36


def tape(cal, keys, m, at):
    rows = [cal[add_months(m, j)] for j in (-2, -1, 0)]
    if any(r["public_by_day"] > at for r in rows):
        raise ValueError("unpublished price")
    ticks = np.array([[r["ticks"][k][0] for k in keys] for r in rows], dtype=np.int64)
    return np.stack(
        (np.sign(ticks[-1] - 1000), np.sign(ticks.prod(axis=0) - 10**9))
    ).astype(float)


def design(local, other, n):
    avg = other.mean(axis=1)
    common = np.column_stack(
        (np.ones(len(n)), np.sign(n), local.T, np.tile(avg, (len(n), 1)))
    )
    return common, (other - avg[:, None]) / np.sqrt(other.shape[1])


def histories(schedule):
    start = 0
    for i, w in enumerate(schedule):
        t = date.fromisoformat(w["origin"]).replace(day=1)
        m = date.fromisoformat(w["reference_month"] + "-01")
        if (
            m not in (add_months(t, -1), add_months(t, -2))
            or str(add_months(t, 6))[:7] != w["target_month"]
            or w["label_ready"] <= w["issued_on"]
            or i
            and w["origin"] <= schedule[i - 1]["origin"]
        ):
            raise ValueError("misaligned clock")
        while start < i and schedule[start]["target_month"] < w["reference_month"]:
            if schedule[start]["label_ready"] >= w["issued_on"]:
                raise ValueError("unpublished training label")
            start += 1
        yield start


def fit(x, y):
    # One independent normal equation per target; no other target's label is used.
    xt = x.transpose(0, 2, 1)
    return np.linalg.solve(xt @ x + 12 * np.eye(x.shape[-1]), xt @ y[:, :, None])[
        :, :, 0
    ]


def predict(common, identity, y):
    count = identity.shape[-1]
    result = {}
    for arm in FITS:
        if arm == "F":
            z = np.stack([np.roll(v, i, axis=1) for i, v in enumerate(identity)])
        else:
            z = {
                "D": identity[:, :0],
                "L": identity[:, :1],
                "Q": identity[:, 1:],
                "B": identity,
            }[arm]
        ext = np.broadcast_to(
            z.reshape(len(z), 1, -1), (*common.shape[:2], z.shape[1] * count)
        )
        x = np.concatenate((common, ext), axis=-1).transpose(1, 0, 2)
        beta = fit(x[:, : y.shape[1]], y)
        result[arm] = (x[:, -1] * beta).sum(axis=1)
        if arm == "B":
            rotated = np.stack([np.roll(z[-1], i, axis=1) for i in range(count)])
            base = (common[-1] * beta[:, :6]).sum(axis=1)
            result["rot"] = base[:, None] + beta[:, 6:] @ rotated.reshape(count, -1).T
    return result


def decide(n, signals):
    sign = direction(n)
    p = dict.fromkeys(ARMS, n)
    for a in FITS:
        if sign * direction(signals[a]) < 0:
            p[a] = -n / 2
    if p["D"] == n:
        p["C"] = p["B"]
    return p


def replay(windows, clock, book, ids, train):
    own, peers = book
    keys = sorted(ids)
    others = sorted(peers[min(peers)]["ticks"])
    if set(keys) & set(others) or (set(keys) | set(others)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    schedule = [clock[w["origin"]] for w in windows]
    common, identity, rows, labels = [], [], [], []
    for i, (w, h) in enumerate(zip(windows, histories(schedule), strict=True)):
        info = schedule[i]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        own_data = tape(own, keys, m, at)
        other_data = tape(peers, others, m, at)
        n = [w["cities"][k]["forecast_pct"]["N"] for k in keys]
        x, z = design(own_data, other_data, n)
        common.append(x)
        identity.append(z)
        while len(labels) < h:
            old = windows[len(labels)]["cities"]
            labels.append([old[k]["observed_sign"] for k in keys])
        forecasts = None
        if h >= MIN_HISTORY:
            forecasts = predict(
                np.array(common), np.array(identity), np.array(labels).T
            )
        cells = {}
        for j, k in enumerate(keys):
            p, detail = dict.fromkeys(ARMS, n[j]), None
            if forecasts is not None:
                signals = {a: float(forecasts[a][j]) for a in FITS}
                p = decide(n[j], signals)
                rot = forecasts["rot"][j]
                if abs(rot[0] - signals["B"]) > EPSILON_PP:
                    raise ValueError("unrotated score mismatch")
                detail = {
                    "scores": signals,
                    "rot": rot,
                    "h": h,
                    "end": schedule[h - 1]["target_month"],
                }
            cells[k] = {**project(w["cities"][k], p), "identity": detail}
        rows.append({"origin": w["origin"], "cities": cells})
    return rows


def audit(rows):
    groups = defaultdict(list)
    loss = defaultdict(list)
    rotations = []
    prefix = {}
    for w in rows:
        for c in w["cities"].values():
            d = c.get("identity")
            if d is None:
                continue
            prefix[w["origin"]] = (d["h"], d["end"])
            p = c["forecast_sign"]
            y = c["observed_sign"]
            b, r = (p[k] != p["N"] for k in "BD")
            tag = "both" if b and r else "B_only" if b else "D_only" if r else "neither"
            groups[tag].append(c)
            for a, v in d["scores"].items():
                loss[a].append((v - y) ** 2)
            v = d["rot"]
            loss["rot"].append(float(np.mean((v - y) ** 2)))
            prob = float(np.mean(p["N"] * v < -EPSILON_PP))
            n = c["forecast_pct"]["N"]
            target = c["observed_pct"]
            rotations.append(
                (
                    prob,
                    -prob * p["N"] * y,
                    prob * (abs(-n / 2 - target) - abs(n - target)),
                )
            )
    return {
        "mature": prefix,
        "mse": {a: fsum(v) / len(v) for a, v in loss.items()},
        "rotation": dict(
            zip(
                ("actions", "net", "sum_error_delta"),
                map(fsum, zip(*rotations, strict=True)),
                strict=True,
            )
        ),
        "splits": {
            tag: {a: paired(cs, a, "N") for a in "BD"} for tag, cs in groups.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    audit = g["audit"]
    checks["beat_F"] = g["pairs"]["B-F"]["net"] > 0
    checks["beat_rotation"] = g["pairs"]["B-N"]["net"] > audit["rotation"]["net"]
    for a in ("D", "rot"):
        checks["mse_" + a] = audit["mse"]["B"] < audit["mse"][a]
    return {}
