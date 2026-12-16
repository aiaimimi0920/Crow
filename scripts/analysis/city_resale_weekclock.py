"""Compare first published areas on a fixed weekday grid without splicing vendors."""

from datetime import date, timedelta
from fractions import Fraction

from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def fits(now, prior, printed):
    if min(now, prior) <= 0:
        return None
    return (2 * now - 1) * 200 <= (2 * prior + 1) * (201 + 2 * printed) and (
        2 * now + 1
    ) * 200 >= (2 * prior - 1) * (199 + 2 * printed)


def calendar(reports, quality, combined):
    by_date = {(r["end"], r["vendor"]): r for r in reports}
    if len(by_date) != len(reports):
        raise ValueError("ambiguous time grid")
    data = {}
    for r in reports:
        code = r["code"]
        stamp = date.fromisoformat(r["end"])
        info = data[code] = {"rows": {}}
        for lag, label in ((1, "week"), (52, "year")):
            before = stamp - timedelta(weeks=lag)
            old = by_date.get((str(before), r["vendor"]))
            if not old or old["ready"] >= r["ready"]:
                continue
            q = info[label] = old["code"]
            for k, vals in r["cities"].items():
                if k not in old["cities"]:
                    continue
                previous = old["cities"][k]
                row = info["rows"].setdefault(k, {})
                clean = not (quality[code][k]["reject"] or quality[q][k]["reject"])
                if lag == 1:
                    row.update(
                        wow=fits(vals[2], previous[2], vals[4]), week_clean=clean
                    )
                else:
                    row.update(
                        yoy=fits(vals[2], previous[2], vals[3]),
                        year_clean=clean,
                        pair=combined[code].get(k, {}).get("aligned"),
                    )
                    if stamp.month == before.month and stamp.year == before.year + 1:
                        row.update(
                            mtd=fits(vals[0], previous[0], vals[1]),
                            shift=before.day - stamp.day,
                        )
    return data


def interval(now, prior):
    if min(now, prior) <= 0:
        raise ValueError("expected positive weekly areas")
    return Fraction(2 * now - 1, 2 * prior + 1), Fraction(2 * now + 1, 2 * prior - 1)


def lead(own, others, h):
    def beats(a, b):
        return a[0] > b[1] if h < 0 else a[1] < b[0]

    counter = sum(beats(own, v) for v in others)
    return beats(own, (1, 1)), counter >= 2 and counter * 2 > len(others)


def arms(ratios, k, h):
    tests = []
    for leg in range(4):
        ok, majority = lead(
            ratios[k][leg], [v[leg] for j, v in ratios.items() if j != k], h
        )
        tests.append((ok, ok and majority))
    a, b, c, d = tests
    return (
        ("P" if a[1] and b[1] else "")
        + ("B" if c[1] and d[1] else "")
        + ("C" if a[0] and b[0] else "")
        + ("D" if b[1] else "")
    )


def prepare(index, reports):
    by_code = {r["code"]: r["cities"] for r in reports}
    result = {}
    for code, r in index.items():
        prev = r.get("week")
        if not prev or "year" not in r or "year" not in index[prev]:
            continue
        codes = [prev, code, index[prev]["year"], r["year"]]
        values = [by_code[q] for q in codes]
        pool = {}
        for k in sorted(set.intersection(*(set(v) for v in values))):
            if not all(index[q]["rows"][k]["year_clean"] for q in (prev, code)):
                continue
            u, v, x, y = [t[k] for t in values]
            pool[k] = [interval(u[2], x[2]), interval(v[2], y[2])] + [
                (Fraction(199 + 2 * w[3], 200), Fraction(201 + 2 * w[3], 200))
                for w in (u, v)
            ]
        result[code] = {
            "codes": codes,
            "arms": {k: [arms(pool, k, h) for h in (-1, 1)] for k in pool},
        }
    return result


def replay(g, parent, groups):
    tape = []
    for w in g["windows"]:
        rows = {}
        for k, r in parent["rows"].get(w["origin"], {}).items():
            code = r["code"]
            item = rows[k] = {"code": code, "actions": ""}
            a = groups.get(code, {}).get("arms", {})
            if k in a:
                h = w["cities"][k]["forecast_sign"]["A"]
                item.update(n=len(a), actions=a[k][int(h > 0)])
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def summarize(z):
    for tag, q in z["signal"].items():
        rows = z["audit"][tag]["ledger"]
        for name, cut in (("all", ""), ("later", "2023-03")):
            seq = [r for r in rows if r["origin"] >= cut and "n" in r]
            q[name] = {
                "n": len(seq),
                "wrong": sum(r["net"] == 1 for r in seq),
                "robust": sum(r["adverse"] == 1 for r in seq),
                "peers": sum(r["n"] >= 3 for r in seq),
                **{
                    a: [
                        sum(a in r["actions"] and r["net"] == v for r in seq)
                        for v in (1, -1)
                    ]
                    for a in "PBCD"
                },
            }
        q["without_cd"] = sum(
            r["net"] for r in rows if r["city"] != "成都" and "P" in r["actions"]
        )
