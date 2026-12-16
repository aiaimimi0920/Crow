"""Credit veto against the exact prior pivot; all rows remain in the denominator."""

from __future__ import annotations

from collections import Counter

from .city_breadth_metrics import summarize
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP


def _risk(cs: list[dict]) -> dict:
    wrong = sum(not hit(c, "initial") for c in cs)
    return {"n": len(cs), "wrong": wrong, "error_rate": wrong / len(cs) if cs else None}


def split(ws: list[dict], *, intervals: bool = False) -> dict:
    cs = [c for w in ws for c in w["cities"].values()]
    ready = [
        c
        for w in ws
        if w["credit"]["sign"]
        for c in w["cities"].values()
        if c["forecast_sign"]["initial"]
    ]
    return {
        **summarize(ws, intervals=intervals),
        "states": dict(Counter(w["credit"]["state"] for w in ws)),
        "three_month": scores(cs, "three_month"),
        "vs_three_month": paired(cs, "candidate", "three_month"),
        "conflict": _risk([c for c in ready if c["conflict"]]),
        "agreement": _risk([c for c in ready if not c["conflict"]]),
        "vetoed": _risk([c for c in cs if c["veto"]]),
    }


def evaluate(ws: list[dict], *, aggregate: bool) -> dict:
    recent = [w for w in ws if w["origin"][:7] >= "2020-07"]
    return {
        "windows": ws,
        "all": split(ws, intervals=aggregate),
        "recent": split(recent, intervals=aggregate),
        "newer": split([w for w in ws if w["newer"]]),
        "not_newer": split([w for w in ws if not w["newer"]]),
    }


def acceptable(slice_: dict, *, gain: bool) -> bool:
    o = slice_["overall"]
    return (
        o["n"] > 0
        and o["net"] >= int(gain)
        and o["mae_delta_pp"] <= EPSILON_PP
        and o["candidate"]["directional_n"] >= o["initial"]["directional_n"]
    )


def select(proxy: dict) -> dict:
    day = proxy["aggregate"]["initial"]
    main = day["all"]
    end = proxy["aggregate"]["revision"]
    o = main["overall"]
    a, b = o["initial"]["balanced"], o["candidate"]["balanced"]
    checks = {
        "initial": acceptable(main, gain=True)
        and a is not None
        and b is not None
        and b > a,
        "beats_three_month": main["vs_three_month"]["net"] > 0,
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "exclude_year": bool(main["exclude_year"])
        and all(x["net"] >= 0 for x in main["exclude_year"].values()),
        "recent": acceptable(day["recent"], gain=True),
        "revision": all(acceptable(end[k], gain=False) for k in ("all", "recent")),
        "two_bands": sum(
            s["initial"]["all"]["overall"]["net"] > 0 for s in proxy["sizes"].values()
        )
        >= 2,
    }
    return {"checks": checks, "eligible_for_forward_comparison": all(checks.values())}
