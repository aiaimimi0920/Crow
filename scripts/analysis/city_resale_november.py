"""Separate a newly matured replay from a new, unscored shadow forecast."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES, add_months

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_newhome_dual_source import tick
from .city_precision import signal
from .city_transfer_tables import _market_cn, read_page
from .run_city_pivot import pivot


def select(rows, width, keys):
    if len(keys) != 68 or set(keys) & set(HOLDOUT_CITIES):
        raise ValueError("outside the frozen panel")
    picked = {}
    for row in rows:
        for i in (0, width):
            if i >= len(row) or row[i] not in keys:
                continue
            k = row[i]
            if len(row) != 2 * width or k in picked:
                raise ValueError("duplicate or misaligned row")
            picked[k] = tick(row[i + 1])
    if set(picked) != set(keys):
        raise ValueError("missing city")
    return dict(sorted(picked.items()))


def parse(raw, source, keys):
    page = read_page(raw, source["snapshot_sha256"])
    if page.published != "2026/12/15 09:30" or source["observation_month"] != "2026-11":
        raise ValueError("wrong release")
    rows, width = _market_cn(page, "2026-11")
    return select(rows, width, keys)


def month(m, j):
    return str(add_months(date.fromisoformat(m + "-01"), j))[:7]


def call(ticks):
    values = [v / 10 for v in ticks]
    x = signal(values)
    u = x["forecast_pct"]["initial"]
    f = {"U": u, "H": x["forecast_pct"]["half_guard"], "V": pivot(u, values[0])}
    return {
        "forecast_pct": f,
        "forecast_sign": {k: direction(v) for k, v in f.items()},
        "warning": x["warning"],
    }


def forecast(panel, days, issued, end):
    if max(m for m, d in days.items() if d <= issued) != end:
        raise ValueError("wrong last visible month")
    months = [month(end, -j) for j in range(6)]
    if any(days[m] > issued for m in months):
        raise ValueError("hidden price")
    return {k: call([panel[m][k] for m in months]) for k in sorted(panel[end])}


def target(ticks):
    if len(ticks) != 6:
        raise ValueError("incomplete horizon")

    def change(h):
        return 100 * (prod(2 * x + h for x in ticks) - 2000**6) / 2000**6

    y = change(0)
    return {
        "observed_pct": y,
        "observed_sign": direction(y),
        "sensitive": direction(change(-1)) != direction(change(1)),
    }


def evaluate(calls, panel, groups):
    cells = {
        k: {**c, **target([panel[month("2026-05", j)][k] for j in range(1, 7)])}
        for k, c in calls.items()
    }
    result = {}
    for name, members in groups.items():
        rows = [cells[k] for k in members]
        result[name] = {
            "n": len(rows),
            "sensitive": sum(c["sensitive"] for c in rows),
            "up": sum(c["observed_sign"] > 0 for c in rows),
            "down": sum(c["observed_sign"] < 0 for c in rows),
            "scores": {a: scores(rows, a) for a in "UHV"},
            "rescued": [
                k for k in members if hit(cells[k], "V") and not hit(cells[k], "U")
            ],
            "lost": [
                k for k in members if hit(cells[k], "U") and not hit(cells[k], "V")
            ],
        }
    return {"cities": cells, "results": result}


def check_shadow(calls, receipt):
    for k in TRAIN_CITIES:
        row = receipt["revision"]["cities"][k]
        f = calls[k]["forecast_pct"]
        expected = {
            "U": row["updated_pct"],
            "H": row["updated_half_guard_pct"],
            "V": receipt["shadow_pivot"]["updated_pct"][k],
        }
        if f != expected or calls[k]["warning"] != row["updated_warning"]:
            raise ValueError("different revision")
