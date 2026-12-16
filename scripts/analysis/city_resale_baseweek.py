"""Check whether two reported period growth rates can share an additive base."""

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from itertools import product
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_loadbridge import adverse
from .city_resale_mtdpace import order
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def compatible(early, week, total):
    # Work in twice the printed units. The combined growth factor is
    # a weighted harmonic mean, monotone in the early share at fixed rates.
    (a, b, c) = [2 * v[0] for v in (early, week, total)]
    (x, y, z) = [200 + 2 * v[1] for v in (early, week, total)]
    if min(a, b, c, x, y, z) <= 1 or abs(a + b - c) > 3:
        return False
    # If the total constraint binds, move the smaller-share numerator
    # or the larger-share denominator just enough to meet it.
    small = (max(a - 1, c - 1 - (b + 1)), min(b + 1, c + 1 - (a - 1)))
    large = (min(a + 1, c + 1 - (b - 1)), max(b - 1, c - 1 - (a + 1)))

    def implied(u, v, d):
        return Fraction(u + v, Fraction(u, x + d) + Fraction(v, y + d))

    return (
        min(implied(*pair, -1) for pair in (small, large)) <= z + 1
        and max(implied(*pair, 1) for pair in (small, large)) >= z - 1
    )


def inspect(reports, allowed):
    result = {}
    for r in reports:
        code = r["code"]
        before = str(date.fromisoformat(r["end"]) - timedelta(days=7))
        prev = [
            q
            for q in reports
            if q["vendor"] == r["vendor"]
            and q["end"] == before
            and q["ready"] < r["ready"]
        ]
        cells = result[code] = {}
        if int(r["end"][-2:]) < 14:
            continue
        for k, values in r["cities"].items():
            if "P" not in allowed[code][k]:
                continue
            old = max(prev, key=order)
            early = old["cities"][k][:2]
            week = values[2:4]
            cells[k] = {
                "previous": old["code"],
                "rates": [early[1], week[1]],
                "aligned": compatible(early, week, values[:2]),
            }
    return result


def decide(seen, h):
    def winner(k, pool, legs):
        return len(pool) >= 3 and all(
            h * pool[k][i] < 0
            and all(h * (v[i] - pool[k][i]) > 1 for j, v in pool.items() if j != k)
            for i in legs
        )

    broad = {k: r["rates"] for k, r in seen.items()}
    strict = {k: v for k, v in broad.items() if seen[k]["aligned"]}
    return {
        k: ("P" if k in strict and winner(k, strict, (0, 1)) else "")
        + ("B" if winner(k, broad, (0, 1)) else "")
        + ("C" if k in strict and winner(k, strict, (1,)) else "")
        + ("D" if k in strict and all(h * x < 0 for x in strict[k]) else "")
        for k in broad
    }


def replay(g, cal, stage, reports, checks, delay):
    keys = sorted({k for r in reports for k in r["cities"]})
    tape = []
    for w in g["windows"]:
        end = history(cal, w, 2 if stage == "initial" else 1)[-1]
        cut = str(date.fromisoformat(w["issued_on"]) - timedelta(days=delay))
        month = str(add_months(date.fromisoformat(w["origin"]).replace(day=1), -1))[:7]
        report = max(
            (
                r
                for r in reports
                if r["end"][:7] == month
                and int(r["end"][8:]) >= 14
                and r["ready"] < cut
            ),
            default=None,
            key=order,
        )
        code = report["code"] if report else None
        rows = {}
        for h in (-1, 1):
            pool = {}
            for k in keys:
                if (
                    k not in w["cities"]
                    or w["cities"][k]["forecast_sign"]["A"] != h
                    or (cal[end][1][k] - 1000) * h <= 0
                ):
                    continue
                rows[k] = {"code": code, "actions": ""}
                if k in checks.get(code, {}):
                    pool[k] = checks[code][k]
            for k, arms in decide(pool, h).items():
                rows[k].update(pool[k], actions=arms)
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def compare(wrong, right):
    h = wrong["h"]
    a, b = [h * (y - x) for x, y in zip(wrong["rates"], right["rates"], strict=True)]

    def rank(d):
        return int(d > 1) - int(d < -1)

    return (
        rank(a),
        rank(b),
        rank(a) if rank(a) == rank(b) else 0,
        int(wrong["size"] < right["size"]) - int(wrong["size"] > right["size"]),
    )


def paired(events):
    pools = defaultdict(list)
    for r in events:
        if r.get("aligned"):
            pools[r["origin"], r["code"], r["h"]].append(r)
    groups = []
    for (t, code, h), seq in pools.items():
        wrong = [r for r in seq if r["adverse"] == 1]
        right = [r for r in seq if r["safe"]]
        pairs = [compare(a, b) for a, b in product(wrong, right)]
        if pairs:
            groups.append(
                {
                    "origin": t,
                    "code": code,
                    "h": h,
                    "n": len(pairs),
                    "wins": [
                        [col.count(1), col.count(-1)]
                        for col in zip(*pairs, strict=True)
                    ],
                }
            )
    summary = []
    for i in range(4):
        scores = [g["wins"][i] for g in groups]
        edges = [(a - b) / g["n"] for (a, b), g in zip(scores, groups, strict=True)]
        summary.append(
            {
                "wins": sum(a for a, b in scores),
                "losses": sum(b for a, b in scores),
                "edge": mean(edges) if edges else None,
            }
        )
    return {"groups": groups, "n": sum(g["n"] for g in groups), "rank": summary}


def summarize(z, g, cal):
    forecasts = {w["origin"]: w["cities"] for w in g["windows"]}
    combined = []
    for tag, q in z["signal"].items():
        seq = z["audit"][tag]["ledger"]
        for r in seq:
            t = date.fromisoformat(r["origin"]).replace(day=1)
            ticks = [cal[add_months(t, j)][1][r["city"]] for j in range(1, 7)]
            r["safe"] = adverse(ticks, -r["h"]) == 1
            r["size"] = abs(forecasts[r["origin"]][r["city"]]["forecast_pct"]["A"])
        combined.extend(seq)
        for key, data in (
            ("all", seq),
            ("later", [r for r in seq if r["origin"] >= "2023-03"]),
        ):
            result = q[key] = {}
            for name, rows in (
                ("eligible", data),
                ("report_selected", [r for r in data if r["code"]]),
                ("paired", [r for r in data if "rates" in r]),
                ("aligned", [r for r in data if r.get("aligned")]),
            ):
                result[name] = [
                    len(rows),
                    sum(r["net"] == 1 for r in rows),
                    sum(r["net"] == -1 for r in rows),
                    sum(r["adverse"] == 1 for r in rows),
                ]
        q["without_cd"] = sum(
            r["net"] for r in seq if r["city"] != "成都" and "P" in r["actions"]
        )
    z["pairs"] = {
        "all": paired(combined),
        "later": paired([r for r in combined if r["origin"] >= "2023-03"]),
    }
