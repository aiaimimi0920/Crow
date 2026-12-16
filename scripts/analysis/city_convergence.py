"""Test the handoff from a financial warning to confirming price breadth."""

from __future__ import annotations

from src.analysis.six_month.contracts import HOLDOUT_CITIES

from .city_barometer import BASKET
from .city_breadth_trend import DATES, signals
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import scores
from .city_paired_study import summarize
from .city_pressure_flow import DISCOVERY
from .city_propagation_metrics import better
from .city_rebound import PAIRS
from .city_rebound import checks as baseline_checks
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score


def decide(old: dict, risk: bool | None, market: int, votes: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    u = pct["U"]
    side = direction(u)
    s, w, c = (side * votes[k] < 0 for k in "SWC")
    eligible = risk is False and side * market < 0
    warning = risk is False and side * market > 0 and s and w and c
    if pct["Q"] != (-u / 2 if warning else pct["A"]) or (eligible and pct["A"] != u):
        raise ValueError("changed Q or agreement layer")
    tests = {"B": s and w and c, "T": True, "S": w and c, "M": s and c, "N": s and w}
    pct.update(
        {k: -u / 2 if eligible and flag else pct["Q"] for k, flag in tests.items()}
    )
    return {
        "eligible": eligible,
        "warning": warning,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(
    ref: Calendar, stage: str, w: dict, original: dict, gap: dict, level: dict
) -> dict:
    if (
        any(x[k] != w[k] for x in (original, gap, level) for k in DATES)
        or set(w["cities"]).intersection((*BASKET, *HOLDOUT_CITIES))
        or w["cities"].keys() != original["cities"].keys()
    ):
        raise ValueError("unmatched evidence or reserved city")
    state = signals(ref, original, stage)
    market = state["side"]["A"] if len(state["net"]) == 6 else 0
    ev = gap["evidence"]
    votes = {
        "S": ev["sides"]["S"],
        "W": level["level"]["side"],
        "C": w["credit"]["sign"],
    }
    if market != gap["side"] or votes != w["votes"] or ev["credit"] != w["credit"]:
        raise ValueError("changed financial or market vote")
    available = {
        "S": ev["sales"].get("ready_on"),
        "W": level["level"].get("available_on"),
        "C": w["credit"].get("visible_on"),
    }
    if any(
        v and (not available[k] or available[k] >= w["issued_on"])
        for k, v in votes.items()
    ):
        raise ValueError("unreleased financial evidence")
    cells = {}
    for city, c in w["cities"].items():
        prior = original["cities"][city]
        if any(c["forecast_pct"][k] != prior["forecast_pct"][k] for k in "UFA"):
            raise ValueError("changed timing control")
        cells[city] = decide(c["forecast_pct"], prior["high_risk"], market, votes)
    return {
        **{k: w[k] for k in DATES},
        "market_side": market,
        "votes": votes,
        "available": available,
        "cities": cells,
    }


def diagnose(rows: list[dict], initial: list[dict], stage: str) -> dict:
    added, months = [], {}
    for i, w in enumerate(rows):
        j = i - int(stage == "initial")
        previous = initial[j] if j >= 0 else None
        if initial[i]["origin"] != w["origin"] or (
            previous and previous["issued_on"] >= w["issued_on"]
        ):
            raise ValueError("wrong prior for attribution")
        changed = []
        for k, c in w["cities"].items():
            if c["forecast_sign"]["B"] == c["forecast_sign"]["Q"]:
                continue
            prior = previous["cities"][k] if previous else None
            c["withdrawn"] = bool(
                prior
                and prior["warning"]
                and prior["forecast_sign"]["U"] == c["forecast_sign"]["U"]
            )
            added.append(c)
            changed.append(c)
        if changed:
            active = [c for c in w["cities"].values() if c["warning"]]
            months[w["origin"]] = {
                "added": paired(changed, "B", "Q"),
                "existing": paired(active, "Q", "A"),
                "withdrawn": paired([c for c in changed if c["withdrawn"]], "B", "Q"),
            }
    return {
        "months": months,
        "withdrawn": paired([c for c in added if c["withdrawn"]], "B", "Q"),
        "other": paired([c for c in added if not c["withdrawn"]], "B", "Q"),
    }


def without(rows: list[dict], years: set[str]) -> dict:
    cells = [
        c for w in rows if w["origin"][:4] not in years for c in w["cities"].values()
    ]
    return {
        "scores": {k: scores(cells, k) for k in "BQ"},
        "pairs": paired(cells, "B", "Q"),
        "net": {
            str(y): paired([c for c in cells if c["observed_sign"] == y], "B", "Q")[
                "net"
            ]
            for y in (-1, 1)
        },
    }


def evaluate(
    prices: Calendar, ref: Calendar, flow: dict, timing: dict, gap: dict, levels: dict
) -> dict:
    result: dict[str, dict] = {}
    for stage in ("initial", "revision"):
        prior = flow[stage]
        windows = prior["windows"]
        aligned = zip(
            windows,
            timing[stage]["windows"],
            gap[stage]["windows"][-len(windows) :],
            levels[stage]["windows"],
            strict=True,
        )
        calls = [project(ref, stage, *args) for args in aligned]
        rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
        initial = rows if stage == "initial" else result["initial"]["windows"]
        out: dict = {
            "windows": rows,
            "diagnostics": diagnose(rows, initial, stage),
            "without_two": without(rows, {"2014", "2021"}),
            "without_four": without(rows, DISCOVERY),
        }
        groups = {"all": rows, "early": rows[:-70], "recent": rows[-70:]}
        if "matched" in prior:
            groups["matched"] = rows[-156:]
        for key, group in groups.items():
            stats = summarize(group, PAIRS)
            if key != "early" and any(
                stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"
            ):
                raise ValueError("changed reference scores")
            out[key] = stats
        result[stage] = out
    return result


def checks(panel: dict) -> dict:
    gates = baseline_checks(panel)
    for name in ("without_two", "without_four"):
        test = panel["initial"][name]
        b, q = (test["scores"][k] for k in "BQ")
        gates[name] = (
            better(b, q, False)
            and b["hits"] > q["hits"]
            and b["mae_pp"] <= q["mae_pp"] + EPSILON_PP
            and min(test["net"].values()) >= 0
        )
    return gates
