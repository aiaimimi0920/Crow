"""Use only contemporaneous city votes to distinguish isolated monthly turns."""

from __future__ import annotations

from datetime import date
from itertools import pairwise

from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_breadth import forecasts, update_panel
from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction import direction
from .city_direction_metrics import scores
from .city_liquidity_metrics import episodes
from .city_reversal_metrics import paired
from .city_rolling import HORIZON, Bulletin, Clock
from .run_city_pivot import compare, pivot
from .run_city_precision import STAGES


def calls(trend: dict[str, float], latest: dict[str, float]) -> dict:
    signs = {k: direction(latest[k] - 100) for k in TRAIN_CITIES}
    out = {}
    for k in TRAIN_CITIES:
        votes = sum(signs[j] * signs[k] > 0 for j in TRAIN_CITIES if j != k)
        a = trend[k]
        p = pivot(a, latest[k])
        values = {"initial": a, "pivot": p, "candidate": p if votes >= 2 else a}
        out[k] = {
            "last_index": latest[k],
            "votes": votes,
            "forecast_pct": values,
            "forecast_sign": {key: direction(val) for key, val in values.items()},
        }
    return out


def apply(w: dict, prior: dict | None) -> dict:
    cells = w["cities"]
    prediction = calls(
        {k: c["forecast_pct"]["initial"] for k, c in cells.items()},
        {k: c["last_index"] for k, c in cells.items()},
    )
    if prior and any(
        prior[tag] != w[tag]
        for tag in ("origin", "last_observation", "issued_on", "target_month")
    ):
        raise ValueError("unmatched prior timing")
    for k, c in prediction.items():
        old = cells[k]
        if c["forecast_pct"]["pivot"] != old["forecast_pct"]["candidate"]:
            raise ValueError("pivot calculation diverged")
        for key in ("observed_pct", "observed_sign"):
            c[key] = old[key]
        if prior:
            ref = prior["cities"][k]
            if (
                any(
                    c["forecast_pct"][q] != ref["forecast_pct"][q]
                    for q in ("initial", "pivot")
                )
                or c["observed_pct"] != ref["observed_pct"]
                or c["observed_sign"] != ref["observed_sign"]
            ):
                raise ValueError("prior controls or targets diverged")
    return {**w, "cities": prediction, "added": prior is None}


def expand(
    parts: list[list[Bulletin]], prior: dict, clock: Clock, as_of: date
) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {k: [] for k in STAGES}
    known = {k: {w["origin"]: w for w in prior[k]["windows"]} for k in STAGES}
    for rows in parts:
        if len(rows) < 11 or any(
            b.release.month != add_months(a.release.month, 1) for a, b in pairwise(rows)
        ):
            raise ValueError("requires separate contiguous price segments")
        days = [r.release.month.replace(day=12) for r in rows[4:-HORIZON]]
        timing = update_panel(rows, days, as_of, clock)
        if len(timing) != (len(days) if clock == "publication_proxy" else 0):
            raise ValueError("unexpected visible origin count")
        for stage in STAGES:
            ws = compare(rows, timing, stage, clock)
            for i, w in enumerate(ws):
                old = known[stage].pop(w["origin"], None)
                if (old is None) != (i < 3) or (
                    out[stage] and w["origin"] <= out[stage][-1]["origin"]
                ):
                    raise ValueError("unexpected new or duplicate origin")
                out[stage].append(apply(w, old))
    for stage in STAGES:
        if sum(not w["added"] for w in out[stage]) != len(prior[stage]["windows"]):
            raise ValueError("missing prior origin")
    return out


def forward(rows: list[Bulletin], as_of: date, ref: dict) -> dict:
    d = forecasts(rows, as_of, as_of, "retrieval")
    if (
        not d
        or ref["clock"] != "retrieval"
        or ref["accuracy"] is not None
        or any(d[q] != ref[q] for q in ("origin", "last_observation", "target_month"))
    ):
        raise ValueError("different forward observation")
    last = next(
        r.release for r in rows if str(r.release.month)[:7] == d["last_observation"]
    )
    cities = calls(d["initial"], last.indices)
    if any(
        c["forecast_pct"][q] != ref["cities"][k]["forecast_pct"][q]
        for k, c in cities.items()
        for q in ("initial", "pivot")
    ):
        raise ValueError("changed forward controls")
    return {
        "origin": str(as_of),
        "clock": "retrieval",
        "accuracy": None,
        "target_month": d["target_month"],
        "last_observation": d["last_observation"],
        "cities": cities,
    }


def measure(ws: list[dict], intervals: bool = False) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    flips = [
        c for c in cs if c["forecast_sign"]["pivot"] * c["forecast_sign"]["initial"] < 0
    ]
    return {
        **summarize(ws, intervals=intervals),
        "pivot": scores(cs, "pivot"),
        "pivot_change": paired(cs, "pivot", "initial"),
        "vs_pivot": paired(cs, "candidate", "pivot"),
        "pivot_by_votes": {
            n: paired([c for c in flips if c["votes"] == n], "pivot", "initial")
            for n in range(4)
        },
        "six_offsets": [
            paired(
                [
                    c
                    for w in ws
                    if int(w["origin"][5:7]) in (m, m + 6)
                    for c in w["cities"].values()
                ],
                "candidate",
                "initial",
            )
            for m in range(1, 7)
        ],
    }


def evaluate(ws: list[dict], aggregate: bool) -> dict:
    return {
        "windows": ws,
        "all": measure(ws, aggregate),
        "reviewed": measure([w for w in ws if not w["added"]], aggregate),
        "added": measure([w for w in ws if w["added"]]),
        "recent": measure([w for w in ws if w["origin"][:7] >= "2020-07"], aggregate),
        "episodes": episodes(ws) if aggregate else None,
    }


def decision(proxy: dict) -> dict:
    def improves(g: dict) -> bool:
        a, b = [g["overall"][key]["balanced"] for key in ("initial", "candidate")]
        return acceptable(g, gain=True) and a is not None and b is not None and b > a

    day, new = proxy["aggregate"]["initial"], proxy["aggregate"]["revision"]
    main = day["all"]
    bands = [d["initial"] for d in proxy["sizes"].values()]
    checks = {
        "reviewed": improves(day["reviewed"]),
        "expanded": improves(main),
        "beats_pivot": all(
            day[key]["vs_pivot"]["net"] > 0 for key in ("reviewed", "all")
        ),
        "recent": improves(day["recent"]),
        "revision": all(acceptable(new[k], gain=False) for k in ("all", "recent")),
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["n"] and x["net"] >= 0 for x in main["exclude_year"].values()),
        "two_bands": sum(acceptable(g["all"], gain=True) for g in bands) >= 2,
        "new_origins": all(
            g["added"]["overall"]["n"] and g["added"]["overall"]["net"] >= 0
            for g in [day, *bands]
        ),
    }
    return {"checks": checks, "retain_comparison": all(checks.values())}
