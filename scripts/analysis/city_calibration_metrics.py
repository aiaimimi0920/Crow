"""Score the direction and the reliability of the original direction separately."""

from __future__ import annotations

from datetime import date
from itertools import groupby
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_decay_stability import blocks
from .city_direction_metrics import hit, scores
from .city_liquidity_metrics import episodes
from .city_reversal_metrics import paired


def _auc(pairs: list[tuple[float, bool]]) -> float | None:
    """Concordance for ranking A hits above A misses, giving ties half credit."""
    negatives = 0
    concordant = 0.0
    for _, group in groupby(sorted(pairs), key=lambda r: r[0]):
        outcomes = [ok for _, ok in group]
        wins = sum(outcomes)
        losses = len(outcomes) - wins
        concordant += wins * (negatives + losses / 2)
        negatives += losses
    n = negatives * (len(pairs) - negatives)
    return concordant / n if n else None


def calibration(cs: list[dict], prefix: str = "") -> dict:
    rows = [
        (c[prefix + "p"], c[prefix + "constant"], hit(c, "initial"))
        for c in cs
        if c[prefix + "p"] is not None
    ]
    bins = []
    for i in range(5):
        group = [(p, y) for p, _, y in rows if min(int(5 * p), 4) == i]
        bins.append(
            {
                "lower": i / 5,
                "n": len(group),
                "mean_p": mean(p for p, _ in group) if group else None,
                "frequency": mean(y for _, y in group) if group else None,
            }
        )
    model = mean((p - y) ** 2 for p, _, y in rows) if rows else None
    ref = mean((q - y) ** 2 for _, q, y in rows) if rows else None
    return {
        "n": len(rows),
        "brier": model,
        "constant_brier": ref,
        "better": model is not None and ref is not None and model < ref,
        "auc": _auc([(p, y) for p, _, y in rows]),
        "constant_auc": _auc([(q, y) for _, q, y in rows]),
        "bins": bins,
    }


def uncertainty(ws: list[dict]) -> dict:
    if not ws:
        return {}
    start = date.fromisoformat(ws[0]["origin"]).replace(day=1)
    values = []
    for i, w in enumerate(ws):
        if w["origin"][:7] != str(add_months(start, i))[:7]:
            raise ValueError("nonconsecutive fitted months")
        changes = []
        for c in w["cities"].values():
            if c["p"] is not None:
                y = hit(c, "initial")
                changes.append((c["p"] - y) ** 2 - (c["constant"] - y) ** 2)
        if not changes:
            raise ValueError("no probability in a fitted month")
        values.append(100 * mean(changes))
    return {size: blocks({"brier_x100": values}, size) for size in (12, 24)}


def evaluate(ws: list[dict], aggregate: bool) -> dict:
    def subset(rows: list[dict]) -> dict:
        cells = [c for w in rows for c in w["cities"].values()]
        return {
            **summarize(rows, intervals=aggregate),
            "pivot": scores(cells, "pivot"),
            "transfer": paired(cells, "transfer", "initial"),
            "risk": calibration(cells),
            "other_risk": calibration(cells, "other_"),
        }

    fitted = [w for w in ws if w["model"]["coefficients"] is not None]
    return {
        "windows": ws,
        "all": subset(ws),
        "fitted": subset(fitted),
        "recent": subset([w for w in ws if w["origin"][:7] >= "2020-07"]),
        "episodes": episodes(ws) if aggregate else None,
        "risk_intervals": uncertainty(fitted) if aggregate else None,
    }


def decision(proxy: dict) -> dict:
    def improves(group: dict) -> bool:
        o = group["overall"]
        a, b = o["initial"]["balanced"], o["candidate"]["balanced"]
        return (
            acceptable(group, gain=True) and a is not None and b is not None and b > a
        )

    day, new = proxy["aggregate"]["initial"], proxy["aggregate"]["revision"]
    main = day["all"]
    bands = [s["initial"]["all"] for s in proxy["sizes"].values()]
    checks = {
        "all": improves(main),
        "recent": improves(day["recent"]),
        "beats_pivot": main["overall"]["candidate"]["hits"] > main["pivot"]["hits"],
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["n"] and x["net"] >= 0 for x in main["exclude_year"].values()),
        "revision_all": acceptable(new["all"], gain=False),
        "revision_recent": acceptable(new["recent"], gain=False),
        "transfer": main["transfer"]["net"] > 0,
        "two_bands": sum(acceptable(s, gain=True) for s in bands) >= 2,
    }
    risk = {}
    for stage, group in proxy["aggregate"].items():
        risk[stage + "_fitted"] = group["fitted"]["risk"]["better"]
        risk[stage + "_recent"] = group["recent"]["risk"]["better"]
        risk[stage + "_transfer"] = group["fitted"]["other_risk"]["better"]
    risk["two_bands"] = sum(s["risk"]["better"] for s in bands) >= 2
    return {
        "direction_checks": checks,
        "retain_direction_comparison": all(checks.values()),
        "risk_checks": risk,
        "retain_ranking_observation": all(risk.values()),
    }
