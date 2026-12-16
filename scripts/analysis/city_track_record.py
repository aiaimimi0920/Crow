"""Causal city-local scorecards for resolving price disagreements."""

from __future__ import annotations

from collections import deque
from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_rebound import checks as baseline_checks
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_size_vote import change
from .city_turn_gate import score

BOOKS = ("B", "S", "N")


class Record:
    """Select when issued, score only as labels mature, and never recycle skipped months."""

    def __init__(self, city: str):
        if city in (*BASKET, *HOLDOUT_CITIES):
            raise ValueError("reserved or overlapping city")
        self.city = city
        self.pending: deque[tuple[date, int, list[str]]] = deque()
        self.last: dict[str, date] = {}
        self.wins = {k: {"market": 0, "local": 0} for k in BOOKS}
        self.audit: list[dict] = []

    def advance(self, prices: Calendar, m: date, at: date) -> None:
        while self.pending and self.pending[0][0] < m:
            end, local, books = self.pending[0]
            ready = max(prices[add_months(end, -i)][0] for i in range(6))
            if ready > at:
                raise ValueError("unreleased training outcome")
            actual = direction(change(prices, end, 6, self.city))
            self.pending.popleft()
            if actual:
                for k in books:
                    self.wins[k]["local" if actual == local else "market"] += 1
            self.audit.append(
                {
                    "target_month": str(end)[:7],
                    "label_ready": str(ready),
                    "first_used": str(at),
                    "books": books,
                    "local": local,
                    "actual": actual,
                }
            )

    def call(self, cell: dict, market: int, end: date) -> dict:
        pct = {k: cell["forecast_pct"][k] for k in "UFAQ"}
        u = pct["U"]
        conflict = market * direction(u) < 0
        eligible = cell["eligible"]
        if eligible and (not conflict or u != pct["Q"]):
            raise ValueError("changed disagreement layer")
        use = {}
        for k, result in self.wins.items():
            ready = sum(result.values()) >= 3
            use[k] = ready and result["market"] > result["local"]
            if k == "B":
                use["M"] = ready
        use["T"] = True
        pct.update({k: -u / 2 if eligible and v else pct["Q"] for k, v in use.items()})
        selected = [
            k
            for k in BOOKS
            if (eligible or (k == "N" and conflict))
            and (k == "S" or k not in self.last or end >= add_months(self.last[k], 6))
        ]
        if selected:
            self.pending.append((end, direction(u), selected))
            for k in selected:
                self.last[k] = end
        return {
            "eligible": eligible,
            "selected": selected,
            "wins": {k: v.copy() for k, v in self.wins.items()},
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
        }


def walk(prices: Calendar, stage: str, windows: list[dict]) -> tuple[list[dict], dict]:
    records = {k: Record(k) for k in windows[0]["cities"]}
    calls = []
    last = None
    for w in windows:
        at = date.fromisoformat(w["issued_on"])
        origin = date.fromisoformat(w["origin"])
        m = add_months(origin.replace(day=1), -GAP[stage])
        end = add_months(origin.replace(day=1), 6)
        if (
            origin.day != 12
            or not origin <= at < add_months(origin.replace(day=1), 1)
            or (stage == "initial") != (origin == at)
            or w["target_month"] != str(end)[:7]
            or w["reference_month"] != str(m)[:7]
            or prices[m][0] > at
            or (stage == "revision" and prices[m][0] != at)
            or (last and add_months(last, 1) != origin)
            or w["cities"].keys() != records.keys()
        ):
            raise ValueError("changed schedule or city panel")
        last = origin
        cells = {}
        for city, record in records.items():
            record.advance(prices, m, at)
            cells[city] = record.call(w["cities"][city], w["market_side"], end)
        calls.append(
            {
                **{k: w[k] for k in DATES},
                "market_side": w["market_side"],
                "cities": cells,
            }
        )
    return calls, {city: r.audit for city, r in records.items()}


def diagnostics(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values() if c["eligible"]]
    ready = [c for c in cells if sum(c["wins"]["B"].values()) >= 3]
    changed = [c for c in ready if c["forecast_sign"]["B"] != c["forecast_sign"]["Q"]]
    unchanged = [c for c in ready if c["forecast_sign"]["B"] == c["forecast_sign"]["Q"]]
    return {
        "opportunities": len(cells),
        "ready": paired(ready, "T", "Q"),
        "taken": paired(changed, "T", "Q"),
        "skipped": paired(unchanged, "T", "Q"),
        "other_years": paired(
            [
                c
                for w in rows
                if w["origin"][:4] not in ("2021", "2023")
                for c in w["cities"].values()
            ],
            "B",
            "Q",
        ),
    }


def evaluate(prices: Calendar, stage: str, prior: dict) -> dict:
    windows = prior["windows"]
    calls, audit = walk(prices, stage, windows)
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "audit": audit}
    for key in ("all", "matched", "recent", "early"):
        if key not in prior:
            continue
        group = {
            "all": rows,
            "matched": rows[-156:],
            "recent": rows[-70:],
            "early": rows[:-70],
        }[key]
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out[key] = {**stats, "diagnostics": diagnostics(group)}
    return out


def checks(panel: dict) -> dict:
    gates = baseline_checks(panel)
    info = panel["initial"]["all"]["diagnostics"]
    gates["beats_both_on_ready"] = (
        info["taken"]["net"] > 0 and info["skipped"]["net"] < 0
    )
    gates["other_years"] = info["other_years"]["net"] > 0
    return gates
