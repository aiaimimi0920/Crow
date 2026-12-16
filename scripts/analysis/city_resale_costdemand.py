"""Separate transmission to home sales and deposits from lower money rates."""

from collections import Counter, defaultdict

from . import city_resale_billturn as market
from . import city_resale_moneycost as cost
from .city_direction import direction
from .city_fold_harness import project
from .run_city_buyer_funds import latest

KNOWN = {"2014", "2015", "2017", "2023"}


def confirm(ev, row):
    def side(key):
        x = row[key + "_yoy_tenths"] if row else None
        return direction(x) if x is not None else None

    volume, paid = side("residential"), side("deposit")
    demand = volume if volume and volume == paid else 0
    c = ev["votes"]["B"]
    if None in (volume, paid):
        tag = "missing"
    elif not demand:
        tag = "mixed"
    else:
        tag = "confirmed" if c == demand else "opposed" if c else "no_signal"
    return {
        **ev,
        "sales_month": row["observation_month"] if row else None,
        "demand": [volume, paid],
        "tag": tag,
        "votes": {
            "B": cost.agree(c, demand),
            "C": c,
            "Y": cost.agree(c, volume),
            "P": cost.agree(c, paid),
            "H": cost.agree(ev["votes"]["Y"], demand),
        },
    }


def audit(rows):
    out = market.audit(rows)
    buckets = defaultdict(Counter)
    effects = Counter()
    years = Counter()
    for w in rows:
        cells = w["cities"]
        ev = next(iter(cells.values())).get("credit_turn")
        if not ev or ev["market"] * ev["votes"]["C"] >= 0:
            continue
        c = ev["votes"]["C"]
        old = [
            cell["observed_sign"] * c
            for cell in cells.values()
            if cell["forecast_sign"]["A"] != cell["forecast_sign"]["C"]
        ]
        net = sum(old)
        bucket = buckets[ev["tag"]]
        bucket.update(
            months=1, n=len(old), gained=old.count(1), lost=old.count(-1), net=net
        )
        if len(cells) in (52, 16):
            y = direction(sum(cell["observed_sign"] for cell in cells.values()))
            bucket.update(correct=int(c == y), wrong=int(c == -y))
        if ev["votes"]["B"] and old:
            effects[ev["sales_month"]] += net
            years[w["origin"][:4]] += net
    out["transmission"] = {
        "groups": dict(buckets),
        "reports": dict(effects),
        "years": dict(years),
        "drop_report": sum(effects.values()) - max([0, *effects.values()]),
        "other_years": sum(v for k, v in years.items() if k not in KNOWN),
        "without_2023": sum(years.values()) - years["2023"],
    }
    return out


class Study(cost.Study):
    audit = staticmethod(audit)

    def replay(self, windows, clock, book, ids, train):
        records = book[1][0][1]
        rows = super().replay(windows, clock, book, ids, train)
        for w in rows:
            cells = w["cities"]
            t = w["origin"]
            row = latest(records, t, clock[t]["issued_on"])
            ev = confirm(next(iter(cells.values()))["credit_turn"], row)
            for k, c in cells.items():
                f = market.decide(
                    c["forecast_pct"], ev["votes"], ev["market"], c["ticks"]
                )
                if f["C"] != c["forecast_pct"]["B"]:
                    raise ValueError("unmatched prior credit signal")
                cells[k] = {**project(c, f), "credit_turn": ev}
        return rows

    @staticmethod
    def extra_checks(stats, transfer, checks):
        cost.Study.extra_checks(stats, transfer, checks)
        for name, g in (stats | transfer).items():
            for period in ("all", "recent"):
                z = g[period]
                detail = z["audit"]["transmission"]
                if (
                    sum(v["net"] for v in detail["groups"].values())
                    != z["scores"]["C"]["hits"] - z["scores"]["A"]["hits"]
                    or sum(detail["reports"].values()) != z["pairs"]["B-A"]["net"]
                ):
                    raise ValueError("unmatched demand attribution")
            if name in ("joint", "market16"):
                detail = g["all"]["audit"]["transmission"]
                for key in ("drop_report", "other_years", "without_2023"):
                    checks[name + "_demand_" + key] = detail[key] > 0
        return {}
