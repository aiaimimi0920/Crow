"""Learn reversal odds only from previously released reference-market outcomes."""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter, deque
from datetime import date
from fractions import Fraction

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES, market_outcome, signals
from .city_calibration_panel import Calendar
from .city_crosscheck import Reports
from .city_direction import direction
from .city_equity_source import Quotes, relative
from .city_relative import MIN_MONTHS
from .city_sales import Sales, signal
from .city_stall import START

SOURCES = ("S", "P", "E")
CONTROLS = ("B", "X", "Y", "Z", "T", "R")
SUBSETS = {"N": "SPE", "B": "", "X": "PE", "Y": "SE", "Z": "SP"}


def quarter(quotes: Quotes, issued: date) -> dict | None:
    if issued > quotes.dates[-1]:
        raise ValueError("insufficient quote history")
    j = bisect_left(quotes.dates, issued) - 1
    if j < 63:
        return None
    start, stop = quotes.dates[j - 63], quotes.dates[j]
    a, b = quotes.daily[start], quotes.daily[stop]
    side = relative(a, b)
    for x in (a, quotes.monthly.get(start, a)):
        for y in (b, quotes.monthly.get(stop, b)):
            if side != relative(x, y):
                raise ValueError("ambiguous quarter return")
    return {"start": str(start), "stop": str(stop), "side": side}


def evidence(reports: Reports, sales: Sales, at: date, ref: str) -> dict:
    info = reports.before(at, ref)
    demand = signal(sales, at)
    diff = demand.get("delta_tenths")
    equity = quarter(reports.equity, at)
    sides = {
        "S": int(min(diff) > 1) - int(max(diff) < -1) if diff else 0,
        "P": direction(info["credit"]["sign"] + info["money"]["sign"]),
        "E": equity["side"] if equity else 0,
    }
    return {
        "credit": info["credit"],
        "money": info["money"],
        "sales": demand,
        "quarter": equity,
        "sides": sides,
    }


class Odds:
    def __init__(self) -> None:
        self.counts: Counter[int] = Counter()
        self.votes: Counter[tuple[int, str, int]] = Counter()
        self.last: str | None = None

    def add(self, call: dict, result: dict, at: str) -> None:
        if not call["issued_on"] < result["label_ready"] <= at:
            raise ValueError("unreleased market outcome")
        side = call["side"]
        if not side or not result["observed_sign"]:
            return
        y = int(side != result["observed_sign"])
        self.counts[y] += 1
        self.last = call["target_month"]
        for key, vote in call["evidence"]["sides"].items():
            if vote:
                self.votes[y, key, vote * side] += 1

    def likelihood(self, y: int, key: str, aligned: int) -> Fraction:
        n = self.votes[y, key, 1] + self.votes[y, key, -1]
        return Fraction(1 + self.votes[y, key, aligned], 2 + n)

    def estimate(self, side: int, votes: dict) -> dict | None:
        if not side or self.counts.total() < MIN_MONTHS:
            return None
        ratios = {}
        for key in SOURCES:
            x = votes[key] * side
            ratios[key] = (
                self.likelihood(1, key, x) / self.likelihood(0, key, x)
                if x
                else Fraction(1)
            )
        probabilities = {}
        for key, subset in SUBSETS.items():
            value = Fraction(1 + self.counts[1], 1 + self.counts[0])
            for k in subset:
                value *= ratios[k]
            probabilities[key] = str(value / (1 + value))
        return probabilities


def timeline(
    ref: Calendar, stage: str, windows: list[dict], reports: Reports, sales: Sales
) -> list[dict]:
    model = Odds()
    pending: deque[dict] = deque()
    calls: list[dict] = []
    for w in windows:
        m = date.fromisoformat(w["reference_month"] + "-01")
        at = date.fromisoformat(w["issued_on"])
        check = signals(ref, w, stage)
        if (
            min(ref) != START
            or len(check["net"]) != sum(add_months(m, -i) >= START for i in range(6))
            or (
                calls
                and add_months(
                    date.fromisoformat(calls[-1]["issued_on"]).replace(day=1), 1
                )
                != at.replace(day=1)
            )
        ):
            raise ValueError("interrupted market history")
        while pending and pending[0]["target_month"] < w["reference_month"]:
            earlier = pending.popleft()
            end = date.fromisoformat(earlier["target_month"] + "-01")
            if any(ref[add_months(end, -i)][0] > at for i in range(6)):
                raise ValueError("unreleased training target")
            model.add(earlier, market_outcome(ref, earlier), w["issued_on"])
        side = check["side"]["A"] if len(check["net"]) == 6 else 0
        info = evidence(reports, sales, at, w["reference_month"])
        votes = info["sides"]
        probabilities = model.estimate(side, votes)
        opposed = sum(side * v < 0 for v in votes.values())
        flips = {
            k: probabilities is not None and Fraction(probabilities[k]) > Fraction(1, 2)
            for k in SUBSETS
        }
        flips.update(T=opposed == 3, R=opposed >= 2)
        call = {
            **{k: w[k] for k in DATES},
            "side": side,
            "evidence": info,
            "training": {
                "months": model.counts.total(),
                "turns": model.counts[1],
                "last_target": model.last,
            },
            "probabilities": probabilities,
            "flips": flips,
        }
        calls.append(call)
        if side:
            pending.append(call)
    return calls


def apply(call: dict, prior: dict, previous: dict[str, int]) -> dict:
    if set(prior["cities"]).intersection((*BASKET, *HOLDOUT_CITIES)):
        raise ValueError("reserved or overlapping city")
    if any(call[k] != prior[k] for k in DATES):
        raise ValueError("mismatched issue or target")
    cells = {}
    for city, c in prior["cities"].items():
        pct = {k: c["forecast_pct"][k] for k in ("U", "F", "A")}
        eligible = c["flags"] is not None
        if eligible and (
            not call["side"]
            or direction(pct["U"]) != call["side"]
            or pct["U"] != pct["A"]
        ):
            raise ValueError("mismatched agreement layer")
        starts = {}
        for key, flip in call["flips"].items():
            pct[key] = -pct["U"] / 2 if eligible and flip else pct["A"]
            if key in ("N", "T", "R"):
                active = call["side"] if eligible and flip else 0
                token = key + ":" + city
                starts[key] = bool(active and previous.get(token) != active)
                previous[token] = active
        cells[city] = {
            "eligible": eligible,
            "start": starts,
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
        }
    return {**{k: call[k] for k in DATES}, "cities": cells}
