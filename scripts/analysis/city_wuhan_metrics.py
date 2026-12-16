"""Paired effects and how many actual recoveries were observable in Wuhan."""

from __future__ import annotations

from collections import Counter

from .city_breadth_metrics import summarize
from .city_credit_metrics import acceptable
from .city_direction_metrics import scores
from .city_reversal_metrics import paired
from .city_wuhan_demand import CITY


def local(ws: list[dict]) -> dict:
    cs = [w["cities"][CITY] for w in ws]
    return {
        **paired(cs, "candidate", "initial"),
        **{
            k: scores(cs, k)
            for k in (
                "initial",
                "pivot",
                "previous",
                "volume_only",
                "price_only",
                "candidate",
            )
        },
        "by_truth": {
            key: paired(
                [c for c in cs if c["observed_sign"] == sign], "candidate", "initial"
            )
            for key, sign in (("up", 1), ("down", -1), ("flat", 0))
        },
    }


def recoveries(ws: list[dict]) -> dict:
    down = [w for w in ws if w["cities"][CITY]["forecast_sign"]["initial"] < 0]
    ready = [w for w in down if w["demand"]["state"] == "ready"]

    def count(group: list[dict]) -> dict:
        up = [w["origin"] for w in group if w["cities"][CITY]["observed_sign"] > 0]
        return {
            "n": len(group),
            "up": len(up),
            "up_rate": len(up) / len(group) if group else None,
            "up_origins": up,
        }

    return {
        "all_down_calls": count(down),
        "ready": count(ready),
        "confirmed": count(
            [w for w in ready if w["cities"][CITY]["forecast_sign"]["candidate"] > 0]
        ),
        "other": count(
            [w for w in ready if w["cities"][CITY]["forecast_sign"]["candidate"] <= 0]
        ),
        "newer": count([w for w in ready if w["demand"]["newer"]]),
    }


def evaluate(ws: list[dict], *, aggregate: bool) -> dict:
    ready = [w for w in ws if w["demand"]["state"] == "ready"]

    def group(part: list[dict]) -> dict:
        result = summarize(part, intervals=aggregate)
        return {
            "overall": result["overall"],
            "intervals": result["intervals"],
            "wuhan": local(part),
            "recoveries": recoveries(part),
            "states": dict(Counter(w["demand"]["state"] for w in part)),
        }

    return {
        "windows": ws,
        "all": group(ws),
        "original": group([w for w in ws if w["origin"][:7] >= "2012-01"])
        if aggregate
        else None,
        "recent": group([w for w in ws if w["origin"][:7] >= "2020-07"]),
        "ready": local(ready),
        "newer": local([w for w in ready if w["demand"]["newer"]]),
        "exclude_year": {
            y: paired(
                [w["cities"][CITY] for w in ws if w["origin"][:4] != y],
                "candidate",
                "initial",
            )
            for y in sorted({w["origin"][:4] for w in ws})
        },
    }


def decision(proxy: dict) -> dict:
    def improves(result: dict) -> bool:
        a, b = [result[k]["balanced"] for k in ("initial", "candidate")]
        return (
            acceptable({"overall": result}, gain=True)
            and a is not None
            and b is not None
            and b > a
        )

    first = proxy["aggregate"]["initial"]
    revision = proxy["aggregate"]["revision"]
    main = first["all"]["wuhan"]
    checks = {
        f"initial_{g}_{s}": improves(first[g][s])
        for g in ("all", "recent")
        for s in ("overall", "wuhan")
    }
    checks.update(
        {
            "beats_pivot": main["candidate"]["hits"] > main["pivot"]["hits"],
            "beats_vote": main["candidate"]["hits"] > main["previous"]["hits"],
            "exclude_year": bool(first["exclude_year"])
            and all(v["n"] and v["net"] >= 0 for v in first["exclude_year"].values()),
            "revision": all(
                acceptable({"overall": revision[g]["wuhan"]}, gain=False)
                for g in ("all", "recent")
            ),
            "two_bands": sum(
                acceptable({"overall": band["initial"]["all"]["wuhan"]}, gain=True)
                for band in proxy["sizes"].values()
            )
            >= 2,
        }
    )
    return {
        "checks": checks,
        "eligible_for_independent_validation": all(checks.values()),
    }
