"""Does the *same* city's commercial new-home move confirm an incipient resale pivot?"""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_breadth_metrics import summarize
from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP, Bulletin, Clock

A = "initial"
DUAL = "candidate"
CONTROLS = ("resale_only", "new_only", "shrink", "half_guard")


def predict(base: float, guarded: float, resale: float, primary: float | None) -> dict:
    """Take only ex ante inputs, never a scored record."""
    a = direction(base)
    b = direction(resale - 100)
    c = direction(primary - 100) if primary is not None else None
    turn = b * a < 0
    confirm = c is not None and c * a < 0
    active = turn and confirm
    estimates = {
        A: base,
        DUAL: -base / 2 if active else base,
        "resale_only": -base / 2 if turn else base,
        "new_only": -base / 2 if confirm else base,
        "shrink": base / 2 if active else base,
        "half_guard": guarded,
    }
    return {
        "latest_resale_index": resale,
        "latest_new_index": primary,
        "resale_turn": turn,
        "confirmed": active,
        "forecast_pct": estimates,
        "forecast_sign": {p: direction(v) for p, v in estimates.items()},
    }


def _visible(b: Bulletin, at: date, clock: Clock) -> bool:
    return (b.release.available if clock == "retrieval" else b.published) <= at


def attach(
    ws: list[dict], resale: list[Bulletin], primary: list[Bulletin], clock: Clock
) -> list[dict]:
    if clock not in ("retrieval", "publication_proxy"):
        raise ValueError("unexpected confirmation clock")
    existing = {str(b.release.month)[:7]: b for b in resale}
    fresh = {str(b.release.month)[:7]: b for b in primary}
    if len(existing) != len(resale) or len(fresh) != len(primary):
        raise ValueError("duplicate release month")
    if any(
        k not in existing or existing[k].published != v.published
        for k, v in fresh.items()
    ):
        raise ValueError("new and existing homes must match the same bulletin")
    output = []
    for w in ws:
        if "cities" not in w:
            output.append(w)
            continue
        at = date.fromisoformat(w["origin"])
        last = w["last_observation"]
        old = existing[last]
        if not _visible(old, at, clock):
            raise ValueError("invisible initial observation")
        new = fresh.get(last)
        available = new is not None and _visible(new, at, clock)
        cities = {}
        for city in TRAIN_CITIES:
            c = w["cities"][city]
            estimates = c["forecast_pct"]
            p = predict(
                estimates["local"],
                estimates["half_guard"],
                old.release.indices[city],
                new.release.indices[city] if new is not None and available else None,
            )
            cities[city] = {
                **p,
                "observed_sign": c["observed_sign"],
                "observed_pct": c["observed_pct"],
            }
        output.append({**w, "new_available": available, "cities": cities})
    return output


def paired_months(day: list[dict], end: list[dict]) -> set[str]:
    shared = set()
    for left, right in zip(day, end, strict=True):
        m = left["origin"][:7]
        if m != right["origin"][:7] or left["target_month"] != right["target_month"]:
            raise ValueError("different schedule months")
        if left["status"] == right["status"] == "paired":
            if any(
                left["cities"][c]["observed_pct"] != right["cities"][c]["observed_pct"]
                for c in TRAIN_CITIES
            ):
                raise ValueError("different resale targets")
            if left["new_available"] and right["new_available"]:
                shared.add(m)
    return shared


def _risk(cells: list[dict]) -> dict:
    n = len(cells)
    wrong = sum(not hit(c, A) for c in cells)
    return {"n": n, "errors": wrong, "error_rate": wrong / n if n else None}


def describe(group: list[dict], *, full: bool = False) -> dict:
    cells = [c for w in group for c in w["cities"].values()]
    turns = [c for c in cells if c["resale_turn"] and c["latest_new_index"] is not None]
    return {
        **summarize(group, intervals=full),
        "controls": {k: {**scores(cells, k), **paired(cells, k, A)} for k in CONTROLS},
        "confirmed": _risk([c for c in turns if c["confirmed"]]),
        "unconfirmed": _risk([c for c in turns if not c["confirmed"]]),
    }


def breakdown(ws: list[dict], shared: set[str]) -> dict:
    full = [w for w in ws if w["status"] == "paired"]
    common = [w for w in full if w["origin"][:7] in shared]
    if len(common) != len(shared):
        raise ValueError("missing or duplicate shared months")
    return {
        "windows": ws,
        "common": describe(common),
        "earlier": describe([w for w in common if w["origin"][:7] < "2020-07"]),
        "recent": describe([w for w in common if w["origin"][:7] >= "2020-07"]),
        "all": describe(full, full=len(full) == len(ws) and len(ws) >= 24),
    }


def _improved(group: dict) -> bool:
    s = group["overall"]
    b, c = s[A], s[DUAL]
    return (
        s["net"] > 0
        and b["balanced"] is not None
        and c["balanced"] is not None
        and c["balanced"] > b["balanced"]
        and c["directional_n"] >= b["directional_n"]
        and s["mae_delta_pp"] <= EPSILON_PP
    )


def gates(day: dict, end: dict) -> dict:
    main = day["common"]
    checks = {
        "day_12": _improved(main),
        "month_end": _improved(end["common"]),
        "beats_resale_only": main["overall"][DUAL]["hits"]
        > main["controls"]["resale_only"]["hits"],
        "three_cities": sum(x["net"] > 0 for x in main["by_city"].values()) >= 3,
        "both_segments": all(
            day[k]["overall"]["n"] > 0 and day[k]["overall"]["net"] >= 0
            for k in ("earlier", "recent")
        ),
        "exclude_year": bool(main["exclude_year"])
        and all(v["n"] > 0 and v["net"] >= 0 for v in main["exclude_year"].values()),
    }
    return {"checks": checks, "eligible_for_forward_comparison": all(checks.values())}
