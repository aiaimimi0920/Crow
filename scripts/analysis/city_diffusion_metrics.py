"""Joint-month uncertainty for signed edits, magnitude and conditional error rates."""

from __future__ import annotations

from math import ceil

import numpy as np

from .city_complement_metrics import improves
from .city_direction_metrics import error, hit, scores
from .city_equity import compare
from .city_expectations import stable
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_size_stability import sample
from .city_transfer_metrics import CONTROLS


def counts(cells: list[dict]) -> tuple[int, int, int, int]:
    flagged = [c for c in cells if c["warning"] is True]
    quiet = [c for c in cells if c["warning"] is False]
    return (
        len(flagged),
        sum(not hit(c, "union") for c in flagged),
        len(quiet),
        sum(not hit(c, "union") for c in quiet),
    )


def risk(cells: list[dict]) -> dict:
    a, x, b, y = counts(cells)
    return {
        "flagged": a,
        "errors_flagged": x,
        "quiet": b,
        "errors_quiet": y,
        "unavailable": len(cells) - a - b,
        "false_alarms": a - x,
        "error_capture": x / (x + y) if x + y else None,
        "gap_pp": 100 * (x / a - y / b) if a and b else None,
    }


def intervals(rows: list[dict]) -> dict:
    def month(w: dict) -> list[float]:
        cells = list(w["cities"].values())
        return [
            *counts(cells),
            sum(hit(c, "candidate") - hit(c, "union") for c in cells),
            sum(error(c, "candidate") - error(c, "union") for c in cells),
            sum(error(c, "shrunk") - error(c, "rescaled") for c in cells),
        ]

    matrix = np.array([month(w) for w in rows])
    n = len(rows) * len(rows[0]["cities"])

    def bounds(values: np.ndarray) -> list[float]:
        return np.quantile(values, [0.025, 0.975]).tolist()

    result = {}
    for length in (12, 24):
        indices = sample([w["origin"] for w in rows], length)
        a, x, b, y, hits, mae, size = matrix[indices].sum(axis=1).T
        empty = int(np.count_nonzero((a == 0) | (b == 0)))
        result[length] = {
            "empty": empty,
            "gap_pp": None if empty else bounds(100 * (x / a - y / b)),
            "hit_delta_pp": bounds(100 * hits / n),
            "mae_delta_pp": bounds(mae / n),
            "size_delta_pp": bounds(size / n),
        }
    return result


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced diffusion panel")
    cells = [c for w in rows for c in w["cities"].values()]
    omit = {}
    for year in sorted({w["origin"][:4] for w in rows}):
        rest = [
            c for w in rows if w["origin"][:4] != year for c in w["cities"].values()
        ]
        omit[year] = {
            "net": paired(rest, "candidate", "union")["net"],
            "gap_pp": risk(rest)["gap_pp"],
        }
    return {
        "overall": compare(cells),
        "by_truth": {
            str(s): paired(
                [c for c in cells if c["observed_sign"] == s], "candidate", "union"
            )
            for s in (-1, 1)
        },
        "risk": risk(cells),
        "strata": {
            key: risk(
                [c for c in cells if (abs(c["forecast_pct"]["union"]) < 0.3) == small]
            )
            for key, small in (("small", True), ("large", False))
        },
        "size": {
            "rescaled": scores(cells, "rescaled"),
            "shrunk": scores(cells, "shrunk"),
            "by_city": {
                k: paired([w["cities"][k] for w in rows], "shrunk", "rescaled")
                for k in rows[0]["cities"]
            },
        },
        "omit_year": omit,
        "intervals": intervals(rows),
    }


def higher(x: dict) -> bool:
    return x["gap_pp"] is not None and x["gap_pp"] > 0


def decision(panel: dict) -> dict:
    direction, warning, sizing = {}, {}, {}
    for stage in ("initial", "revision"):
        for period in ("all", "recent"):
            key = stage + "_" + period
            g = panel[stage][period]
            o = g["overall"]
            if stage == "initial":
                for ref in CONTROLS:
                    direction[key + "_" + ref] = improves(o, ref)
            else:
                a, b = o["union"]["balanced"], o["candidate"]["balanced"]
                direction[key] = (
                    stable(o, "union") and a is not None and b is not None and b >= a
                )
            warning[key] = higher(g["risk"])
            s = g["size"]
            sizing[key] = (
                s["shrunk"]["mae_pp"]
                < min(o["union"]["mae_pp"], s["rescaled"]["mae_pp"]) - EPSILON_PP
            )
        full = panel[stage]["all"]
        years = full["omit_year"].values()
        blocks = full["intervals"].values()
        if stage == "initial":
            direction["signs"] = all(
                p["n"] and p["net"] >= 0 for p in full["by_truth"].values()
            )
            direction["omit_year"] = all(y["net"] >= 0 for y in years)
            direction["blocks"] = all(b["hit_delta_pp"][0] > 0 for b in blocks)
        warning[stage + "_strata"] = all(higher(p) for p in full["strata"].values())
        warning[stage + "_omit_year"] = all(higher(y) for y in years)
        warning[stage + "_blocks"] = all(
            not b["empty"] and b["gap_pp"][0] > 0 for b in blocks
        )
        cities = full["size"]["by_city"]
        sizing[stage + "_cities"] = sum(
            p["mae_delta_pp"] < -EPSILON_PP for p in cities.values()
        ) >= ceil(2 * len(cities) / 3)
        sizing[stage + "_blocks"] = all(
            b["size_delta_pp"][1] < -EPSILON_PP for b in blocks
        )
    return {"direction": direction, "warning": warning, "sizing": sizing}
