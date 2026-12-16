"""Fit relative city ordering on matured donor months; anchor to today's L."""

from dataclasses import dataclass
from datetime import date
from statistics import mean

import numpy as np

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction


@dataclass(frozen=True)
class CrossSection:
    origin: str
    end: str
    ready: str
    ranks: np.ndarray
    target: np.ndarray


def predictors(fields, pool):
    """Fields are (L, C, teacher, direct, signed growth); no outcome argument."""
    if not pool or len(set(pool)) != len(pool) or set(fields) & set(HOLDOUT_CITIES):
        raise ValueError("invalid ranking panel")
    values = np.asarray(list(fields.values()), dtype=float)
    if values.shape != (len(fields), 5) or not np.isfinite(values).all():
        raise ValueError("missing rank input")
    reference = np.array([fields[k] for k in pool])
    ranks = np.sign(values[:, None, :] - reference).mean(axis=1)
    leader = reference[:, 0]
    anchor = np.array([mean(direction(v) for v in leader), leader.mean()])
    # Each pair contributes opposite signs, so each donor column has zero mean.
    return dict(zip(fields, ranks, strict=True)), anchor


def sample(origin, ready, x, outcomes, pool):
    end = add_months(date.fromisoformat(origin).replace(day=1), 6)
    if date.fromisoformat(ready) < add_months(end, 1):
        raise ValueError("impossible label date")
    y = np.asarray(
        [[direction(outcomes[k]), max(-6, min(6, outcomes[k]))] for k in pool]
    )
    return CrossSection(
        origin, str(end)[:7], ready, np.array([x[k] for k in pool]), y - y.mean(axis=0)
    )


def fit(past, reference, issued):
    rows = [r for r in past if r.end < reference and r.ready < issued]
    trace = {"months": len(rows)}
    if len(rows) < 24:
        return {}, trace
    x = np.concatenate([r.ranks for r in rows])
    y = np.concatenate([r.target for r in rows])
    gram = x.T @ x + 6 * len(rows[0].target) * np.eye(5)
    xy = x.T @ y
    models = {a: np.linalg.solve(gram[:n, :n], xy[:n]) for a, n in (("B", 2), ("R", 5))}
    return models, {
        "months": len(rows),
        "first": rows[0].origin,
        "last": rows[-1].origin,
        "last_end": rows[-1].end,
        "last_ready": max(r.ready for r in rows),
        "coefficients": {a: b.tolist() for a, b in models.items()},
    }


def adjust(leader, estimates):
    out = dict.fromkeys("BRAF", leader)
    sign = direction(leader)
    if sign and estimates:
        for a, (score, size) in estimates.items():
            if direction(score) == direction(size) == -sign:
                out[a] = -leader / 2
        out["A"] = leader * max(0.5, min(1.5, estimates["R"][1] / leader))
        out["F"] = out["R"] if out["R"] != leader else out["A"]
    return out


def replay(windows, clock, pool):
    past: list[CrossSection] = []
    tape: list[dict] = []
    for w in windows:
        origin = w["origin"]
        rows = w["cities"]
        if tape and origin != str(
            add_months(date.fromisoformat(tape[-1]["origin"]), 1)
        ):
            raise ValueError("origin gap")
        trained = w["fit"]["months"] >= 36
        if any((v["raw"] is not None) != trained for v in rows.values()):
            raise ValueError("partial tree panel")
        models, trace = fit(past, w["reference_month"], w["issued_on"])
        if trained:
            fields = {
                k: [v["forecast_pct"]["L"], v["forecast_pct"]["C"], *v["raw"]]
                for k, v in rows.items()
            }
            x, anchor = predictors(fields, pool)
            trace["anchor"] = anchor.tolist()
        elif past:
            raise ValueError("missing tree month")
        cells = {}
        for k, c in rows.items():
            pred = {
                a: (anchor + x[k][: len(beta)] @ beta).tolist()
                for a, beta in models.items()
            }
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f.update(adjust(f["L"], pred))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("changed coverage")
            cells[k] = {
                "forecast_pct": f,
                "forecast_sign": signs,
                "estimate": pred,
                "raw": c["raw"],
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        tape.append(
            {
                "origin": origin,
                "fit": trace,
                "cities": cells,
                "issued_on": w["issued_on"],
                "reference_month": w["reference_month"],
            }
        )
        if trained:
            outcomes = {k: rows[k]["observed_pct"] for k in pool}
            past.append(sample(origin, clock[origin], x, outcomes, pool))
    return tape
