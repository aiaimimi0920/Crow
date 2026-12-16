"""Use absolute and relative new-home moves to resolve local vs market disagreement."""

from __future__ import annotations

from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET, votes
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import _local_day, direction
from .city_paired_study import decision, summarize
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_size_vote import change
from .city_timing import decide
from .city_triage import number
from .city_turn_gate import score
from .city_two_markets_source import MONTHS, UNIVERSE

PAIRS = (
    "B-U",
    "B-F",
    "B-A",
    "B-Q",
    "B-X",
    "B-R",
    "B-M",
    "A-U",
    "X-A",
    "R-A",
    "M-A",
    "P-Q",
    "P-B",
)


def calendars(sources: list[dict], ref: Calendar) -> tuple[Calendar, Calendar]:
    public: Calendar = {}
    actual: Calendar = {}
    if tuple(r["observation_month"] for r in sources) != MONTHS:
        raise ValueError("incomplete commercial history")
    for r in sources:
        m = date.fromisoformat(r["observation_month"] + "-01")
        day = date.fromisoformat(r["public_by_day"])
        checked = _local_day(r["input_available_at"])
        prices = r["city_indices"]
        if (
            day.replace(day=1) != add_months(m, 1)
            or day != ref[m][0]
            or day > checked
            or prices.keys() != set(UNIVERSE)
            or any(number(x) <= 0 for x in prices.values())
        ):
            raise ValueError("invalid matched new-home release")
        public[m], actual[m] = (day, prices), (checked, prices)
    return public, actual


def resolve(old: dict, side: int, local: float | None, peers: list[float]) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    u, a, q = (pct[k] for k in "UAQ")
    conflict = direction(u) * side < 0
    if conflict and q != a:
        raise ValueError("financial warning outside agreement layer")
    net = None
    x = r = 0
    if local is not None:
        if len(peers) != len(BASKET):
            raise ValueError("partial new-home basket")
        net = sum(direction(local - v) for v in peers)
        x, r = direction(local), direction(net)
    for key, vote in (("X", x), ("R", r), ("B", x if x == r else 0), ("M", side)):
        pct[key] = a
        if conflict and vote:
            pct[key] = -u / 2 if vote == side else u
    pct["P"] = pct["B"] if conflict else q
    return {
        "conflict": conflict,
        "new_pct": local,
        "relative_net": net,
        "forecast_pct": pct,
        "forecast_sign": {key: direction(v) for key, v in pct.items()},
    }


def project(ref: Calendar, new: Calendar, stage: str, prior: dict, flow: dict) -> dict:
    at = date.fromisoformat(flow["issued_on"])
    origin = date.fromisoformat(flow["origin"])
    t = origin.replace(day=1)
    m = add_months(t, -GAP[stage])
    basket = votes(ref, m, at)
    cities = flow["cities"]
    if (
        any(flow[k] != prior[k] for k in DATES)
        or origin.day != 12
        or not origin <= at < add_months(t, 1)
        or (stage == "initial") != (origin == at)
        or flow["target_month"] != str(add_months(t, 6))[:7]
        or flow["reference_month"] != str(m)[:7]
        or basket != prior["basket"]
        or cities.keys() != prior["cities"].keys()
        or not cities.keys() <= set(UNIVERSE).difference(BASKET)
    ):
        raise ValueError("unmatched clock, reference or panel")
    side = direction(basket["up"] - basket["down"]) if basket else 0
    months = [add_months(m, -i) for i in range(3)]
    ready = all(j in new and new[j][0] <= at for j in months)
    peers = [change(new, m, 3, k) for k in BASKET] if ready else []
    cells = {}
    for k, c in cities.items():
        src = prior["cities"][k]
        frozen = decide(src["forecast_pct"]["U"], src["high_risk"], basket, False)
        if any(c["forecast_pct"][j] != frozen["forecast_pct"][j] for j in "UFA"):
            raise ValueError("changed reference forecast")
        value = change(new, m, 3, k) if ready else None
        cells[k] = resolve(c["forecast_pct"], side, value, peers)
    return {
        **{k: flow[k] for k in DATES},
        "available_on": str(max(new[j][0] for j in months)) if ready else None,
        "market_side": side,
        "cities": cells,
    }


def diagnostics(rows: list[dict]) -> dict:
    conflicts = [c for w in rows for c in w["cities"].values() if c["conflict"]]
    changed = [
        c for c in conflicts if c["forecast_sign"]["A"] != c["forecast_sign"]["B"]
    ]
    groups = {}
    for name, restore in (("restore", True), ("extra", False)):
        group = [
            c
            for c in changed
            if (c["forecast_sign"]["U"] == c["forecast_sign"]["B"]) == restore
        ]
        groups[name] = {
            str(v): paired([c for c in group if c["forecast_sign"]["B"] == v], "B", "A")
            for v in (-1, 1)
        }
    return {
        "conflicts": len(conflicts),
        "missing": sum(c["new_pct"] is None for c in conflicts),
        "changed": paired(changed, "B", "A"),
        **groups,
    }


def evaluate(
    ref: Calendar, new: Calendar, prices: Calendar, stage: str, prior: list, flow: dict
) -> dict:
    windows = flow["windows"]
    calls = [
        project(ref, new, stage, w, f) for w, f in zip(prior, windows, strict=True)
    ]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows}
    for key, start in (("all", 0), ("matched", -156), ("recent", -70)):
        if key in flow:
            stats = summarize(rows[start:], PAIRS)
            if any(stats["scores"][j] != flow[key]["scores"][j] for j in "UFAQ"):
                raise ValueError("changed two-market control scores")
            out[key] = {**stats, "diagnostics": diagnostics(rows[start:])}
    return out


def checks(panel: dict) -> dict:
    result = decision(panel, "B", ("X", "R", "M"))
    full = panel["initial"]["all"]
    result["years_vs_A"] = all(v["B-A"] >= 0 for v in full["omit_year"].values())
    result["blocks_vs_A"] = all(
        v["B-A"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    truth = panel["initial"]["recent"]["by_truth"]
    result["recent_truth_vs_A"] = all(truth[y]["B-A"]["net"] >= 0 for y in ("-1", "1"))
    return result
