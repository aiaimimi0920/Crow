"""Test a two-source veto of breadth changes; never change an uncontested U."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_credit import signal
from .city_direction import direction
from .city_equity_source import Quotes
from .city_liquidity import Calendar, impulse
from .city_paired_study import summarize
from .city_relative import GAP
from .city_reversal_metrics import paired

CONTROLS = ("C", "M", "E", "B", "N")
PAIRS = tuple(f"V-{k}" for k in ("U", "F", "A", *CONTROLS)) + tuple(
    f"{k}-U" for k in ("A", *CONTROLS)
)


@dataclass(frozen=True)
class Reports:
    credit: dict[date, tuple[date, dict]]
    money: Calendar
    equity: Quotes

    def before(self, issued: date, ref: str) -> dict:
        through = issued - timedelta(days=1)
        c = signal(self.credit, through)
        m = impulse(self.money, through)
        e = self.equity.signal(ref, str(issued), actual=False)
        if c["month"] != m["month"] or not c["month"]:
            raise ValueError("unmatched PBC month")
        return {
            "through": str(through),
            "credit": c,
            "money": m,
            "equity": e,
            "newer": c["month"] > ref,
        }


def decide(old: dict, c: int, m: int, e: int, newer: bool) -> dict:
    u, a = old["U"], old["A"]
    if a != u and (not direction(u) or a != -u / 2):
        raise ValueError("unexpected breadth alternative")
    side = direction(a)
    veto = (c + m) * side < 0 and e * side < 0
    opposed = {k: v * side < 0 for k, v in (("C", c), ("M", m), ("E", e))}
    rules = {
        **opposed,
        "B": sum(opposed.values()) >= 2,
        "V": veto,
        "N": veto and newer,
    }
    pct = {k: old[k] for k in ("U", "F", "A")}
    pct.update({k: u if reject else a for k, reject in rules.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "veto": a != u and veto,
    }


def project(w: dict, stage: str, reports: Reports) -> dict:
    origin = date.fromisoformat(w["origin"])
    at = date.fromisoformat(w["issued_on"])
    base = origin.replace(day=1)
    ref = w["reference_month"]
    if (
        origin.day != 12
        or not origin <= at < add_months(base, 1)
        or (stage == "initial") != (origin == at)
        or str(add_months(base, -GAP[stage]))[:7] != ref
        or str(add_months(base, 6))[:7] != w["target_month"]
        or set(w["cities"]).intersection((*BASKET, *HOLDOUT_CITIES))
    ):
        raise ValueError("unexpected price calendar or city")
    info = reports.before(at, ref)
    c, m = info["credit"]["sign"], info["money"]["sign"]
    e = info["equity"]["side"] if info["equity"] else 0
    return {
        **{k: w[k] for k in ("origin", "issued_on", "reference_month", "target_month")},
        "reports": info,
        "cities": {
            k: decide(city["forecast_pct"], c, m, e, info["newer"])
            for k, city in w["cities"].items()
        },
    }


def mark_starts(rows: list[dict]) -> None:
    previous: dict[str, int] = {}
    last = None
    for w in rows:
        day = date.fromisoformat(w["origin"])
        if last and day != add_months(last, 1):
            raise ValueError("interrupted monthly calendar")
        last = day
        for k, city in w["cities"].items():
            side = city["forecast_sign"]["A"] if city["veto"] else 0
            city["start"] = bool(side) and previous.get(k) != side
            previous[k] = side


def summary(rows: list[dict]) -> dict:
    def vetoes(group: list[dict]) -> dict:
        cs = [c for w in group for c in w["cities"].values() if c["veto"]]
        return {
            "months": len(group),
            "veto_months": sum(
                any(c["veto"] for c in w["cities"].values()) for w in group
            ),
            "all": paired(cs, "V", "A"),
            "starts": paired([c for c in cs if c["start"]], "V", "A"),
        }

    return {
        **summarize(rows, PAIRS),
        "vetoes": {
            "total": vetoes(rows),
            "newer": vetoes([w for w in rows if w["reports"]["newer"]]),
            "not_newer": vetoes([w for w in rows if not w["reports"]["newer"]]),
        },
    }


def evaluate(prior: dict, stage: str, reports: Reports, primary: bool) -> dict:
    windows = prior["windows"]
    rows = [project(w, stage, reports) for w in windows]
    mark_starts(rows)
    for row, w in zip(rows, windows, strict=True):
        row["label_ready"] = w["label_ready"]
        if row["label_ready"][:7] <= row["target_month"]:
            raise ValueError("premature label")
        for key, cell in row["cities"].items():
            old = w["cities"][key]
            cell.update({k: old[k] for k in ("observed_pct", "observed_sign")})
    if (
        len(rows) != (175 if primary else 156)
        or rows[-70]["origin"] != "2020-07-12"
        or rows[-156]["origin"] != "2013-05-12"
    ):
        raise ValueError("unmatched origins")
    result: dict = {"windows": rows}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key == "matched" and not primary:
            continue
        stats = summary(group)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in ("U", "F", "A")):
            raise ValueError("baseline changed")
        result[key] = stats
    return result
