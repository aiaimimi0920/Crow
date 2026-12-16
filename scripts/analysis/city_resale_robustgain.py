"""Joint two-clock, paired city-month gains for a fixed nested model family."""

import numpy as np

from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_paired_study import month_counts, summarize
from .city_resale_modelclash import stress

PAIRS = ("J-N", "K-N", "F-N", "L-N", "K-J", "F-J", "L-J")
STAGES = ("initial", "revision")


def merge(rows, restored):
    result = []
    for w, r in zip(rows, restored, strict=True):
        if (
            w["origin"] != r["origin"]
            or w["issued_on"] != r["issued_on"]
            or w["cities"].keys() != r["cities"].keys()
        ):
            raise ValueError("different model clocks")
        cells = {}
        for k, c in w["cities"].items():
            a = c["forecast_pct"]
            b = r["cities"][k]["forecast_pct"]
            cells[k] = project(
                c, {"J": a["J"], "K": a["K"], "N": a["N"], "F": b["F"], "L": b["L"]}
            )
        result.append({**w, "cities": cells})
    return result


def align(early, late):
    for a, b in zip(early, late, strict=True):
        if (
            any(a[k] != b[k] for k in ("origin", "target_month", "label_ready"))
            or a["issued_on"] != a["origin"]
            or a["issued_on"] >= b["issued_on"]
            or a["cities"].keys() != b["cities"].keys()
            or any(
                c[f] != b["cities"][k][f]
                for k, c in a["cities"].items()
                for f in ("observed_pct", "observed_sign")
            )
        ):
            raise ValueError("different targets or issues")


def simultaneous(estimate, draws):
    if not np.isfinite(draws).all() or not np.isfinite(estimate).all():
        raise ValueError("nonfinite paired changes")
    spread = draws.std(axis=0, ddof=1)
    keep = np.ptp(draws, axis=0) > 1e-12
    lower = [None] * len(estimate)
    critical = None
    if keep.any():
        z = (draws[:, keep] - estimate[keep]) / spread[keep]
        critical = float(np.quantile(z.max(axis=1), 0.95))
        for i in np.flatnonzero(keep):
            lower[i] = float(estimate[i] - critical * spread[i])
    return {"critical": critical, "active": int(keep.sum()), "lower": lower}


def changes(rows, a, b):
    out = []
    for w in rows:
        cs = w["cities"].values()
        out.append(
            [
                sum(int(hit(c, a)) - int(hit(c, b)) for c in cs),
                sum(error(c, b) - error(c, a) for c in cs),
            ]
        )
    return np.asarray(out)


def sensitivity(rows, monthly, a, b):
    delta = monthly[:, 0]
    outside = sum(
        int(x)
        for w, x in zip(rows, delta, strict=True)
        if w["origin"] < "2025-12" and w["origin"][:7] not in ("2024-09", "2024-10")
    )
    worst = int(delta.sum() - np.convolve(delta, np.ones(6), mode="valid").max())
    return {
        "omit_both": outside,
        "omit_six": worst,
        "spaced": stress(rows, a, b)["spaced"],
    }


def estimate(panel):
    align(panel["initial"], panel["revision"])
    rows = panel["initial"]
    days = tuple(w["origin"] for w in rows)
    scale = np.array([100, 1]) / (len(days) * len(rows[0]["cities"]))
    stats = {}
    series = []
    labels = []
    for stage in STAGES:
        ws = panel[stage]
        z = stats[stage] = summarize(ws, PAIRS)
        z["stability"] = {}
        z["joint"] = {}
        for pair in PAIRS:
            a, b = pair.split("-")
            raw = changes(ws, a, b)
            delta = raw * scale
            ref = z["pairs"][pair]
            target = [100 * ref["net"] / ref["n"], -ref["mae_delta_pp"]]
            if not np.allclose(delta.sum(axis=0), target, atol=1e-12, rtol=0):
                raise ValueError("mismatched gain scale")
            z["stability"][pair] = sensitivity(ws, raw, a, b)
            series.append(delta)
            labels.append((stage, pair))
    matrix = np.column_stack(series)
    for length in (12, 24):
        counts = month_counts(days, length)
        if counts.shape != (4000, len(days)):
            raise ValueError("different draw count")
        bounds = simultaneous(matrix.sum(axis=0), counts @ matrix)
        lower = bounds.pop("lower")
        for stage in STAGES:
            stats[stage]["joint"][length] = {**bounds, "bounds": {}}
        for i, (stage, pair) in enumerate(labels):
            stats[stage]["joint"][length]["bounds"][pair] = {
                "hit_pp": lower[2 * i],
                "mae_reduction_pp": lower[2 * i + 1],
            }
    return stats


def clears(z, pair):
    return all(
        value is not None and value > 0
        for block in z["joint"].values()
        for value in block["bounds"][pair].values()
    )


def gates(result):
    def ok(pair):
        return (
            all(clears(result[tag], pair) for tag in ("all", "recent"))
            and min(result["all"]["stability"][pair].values()) > 0
        )

    return {
        "core": ok("J-N"),
        "volume": all(ok(p) for p in ("K-N", "F-N", "K-J", "F-J")),
    }
