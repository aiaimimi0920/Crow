"""Compare adjacent R calls using only known seasonal and trailing boundary ratios."""

from collections import Counter
from datetime import date
from fractions import Fraction
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_bullmix import dedup
from .city_resale_bullrelease import passes
from .city_resale_fernfold import panels
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels
from .city_resale_streakjoint import calls
from .city_resale_turnfern import settle
from .city_resale_volpresence import pressure
from .city_resale_whmix import month


def bridges(a, b, ticks, stress):
    d = direction(b)
    if d * direction(a) != -1 or min(a, b) <= -100:
        raise ValueError("expected opposite valid calls")
    if None in ticks:
        return ""
    scale = (100 + Fraction(str(a))) * (100 + Fraction(str(b)))

    def keep(outgoing, incoming, shift):
        ratio = Fraction(2 * incoming + shift, 2 * outgoing - shift)
        return d * (scale * ratio - 10000) < 0

    shift = d if stress else 0
    yearly = keep(*ticks[:2], shift)
    latest = keep(*ticks[2:], shift)
    return "".join(
        k
        for k, v in zip(
            "PBCD", (yearly and latest, keep(1, 1, 0), yearly, latest), strict=True
        )
        if v
    )


def turnbook(g, s, tape, cal):
    groups = g["groups"]
    folds = panels(groups)
    voters = {
        k: set(groups["other48"]) - set(cities)
        for j, cities in folds.items()
        if j != "simple"
        for k in cities
    }
    default = set(groups["other48"])
    book = {}
    for i, (t, day, cells) in enumerate(tape[20:], 20):
        u, prior, prev = tape[i - 1]
        if (
            day <= prior
            or month(t, -1) != u[:7]
            or prev.keys() != cells.keys()
            or len(cells) != 68
        ):
            raise ValueError("incomplete adjacent panel")
        m = history(cal, g["windows"][i], 2 if s == "initial" else 1)[-1]
        origin = date.fromisoformat(t).replace(day=1)
        ms = [add_months(origin, -12), add_months(origin, -6), add_months(m, -6), m]
        if any(j > m or str(cal[j][0]) > day for j in ms):
            raise ValueError("future boundary proxy")
        turned = {
            k for k in cells if direction(prev[k]["R"]) * direction(cells[k]["R"]) < 0
        }
        for k in sorted(turned):
            a, b = prev[k]["R"], cells[k]["R"]
            ticks = [cal[j][1].get(k) for j in ms]
            peers = sorted(turned & voters.get(k, default))
            rules = bridges(a, b, ticks, True)
            book[t, k] = {
                "origin": t,
                "issued": day,
                "month": str(m)[:7],
                "stage": s,
                "city": k,
                "prior": u,
                "old": a,
                "R": b,
                "h": direction(b),
                "ticks": ticks,
                "peers": peers,
                "rules": rules,
                "nominal": bridges(a, b, ticks, False),
                "actions": rules if len(peers) <= 1 else "",
            }
    return book


def rows_for(book, previous):
    rows = []
    for a in previous["ledger"]:
        r = book.pop((a["origin"], a["city"]))
        if any(r[k] != a[k] for k in ("R", "month", "h", "issued", "stage")):
            raise ValueError("different turn")
        r["status"] = (
            "cold" if a["p"] is None else "alert" if "P" in a["actions"] else "quiet"
        )
        rows.append(r)
    return rows


def resolve(rows, targets, cal):
    settle(rows, targets, cal)
    for r in rows:
        old = direction(targets[r["prior"], r["city"]][0])
        new = direction(targets[r["origin"], r["city"]][0])
        d = r["h"]
        r["correct"] = [int(-d * old), int(d * new)]
        r["changed"] = old * new < 0


def totals(rows):
    return {
        "n": len(rows),
        "missing": sum(None in r["ticks"] for r in rows),
        "net": sum(r["net"] for r in rows),
        "adverse": sum(r["adverse"] for r in rows),
        "wrong": sum(r["net"] > 0 for r in rows),
        "changes": sum(r["changed"] for r in rows),
        "flip": fsum(r["delta"] for r in rows),
        "half": fsum(r["half"] for r in rows),
        "pairs": dict(Counter(",".join(map(str, r["correct"])) for r in rows)),
    }


def buckets(rows):
    out = {}
    for n in range(3):
        part = [r for r in rows if min(len(r["peers"]), 2) == n]
        out[str(n)] = {
            "all": totals(part),
            "bridge": totals([r for r in part if "P" in r["rules"]]),
            "nominal": totals([r for r in part if "P" in r["nominal"]]),
            "status": {
                s: totals([r for r in part if r["status"] == s])
                for s in ("cold", "quiet", "alert")
            },
        }
    return out


def assess(seq, keys, targets, rows, prior, ref):
    q = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        part = [r for r in rows if r["origin"] >= seq[i][0]]
        v = q[tag] = evaluate(seq[i:], keys, targets, part)
        for a in "JR":
            if any(
                x != prior[tag]["scores"][a][key] or x != ref[tag]["scores"][a][key]
                for key, x in v["scores"][a].items()
            ):
                raise ValueError("unpaired baseline")
        v["previous"] = ref[tag]["scores"]["P"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["selected"] = {
            a: totals([r for r in part if a in r["actions"]]) for a in "PBCD"
        }
        v["buckets"] = buckets(part)
    return q


def finalize(out):
    for group in GROUPS:
        rows = [r for z in out.values() for r in z[group]["ledger"]]
        for z in out.values():
            q = z[group]
            q["paired"] = dedup(rows, "P")
            z["checks"][group] = passes(q) and all(
                sc["P"]["hits"] > sc["B"]["hits"] and sc["P"]["mae"] <= sc["B"]["mae"]
                for sc in (q[tag]["scores"] for tag in ("all", "recent"))
            )
    return out


def replay(panel, old, cal, previous, reference):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        book = turnbook(g, s, tape, cal)
        z = out[s] = {"checks": {"independent": False}}
        targets = labels(g["windows"], cal)
        for group in GROUPS:
            prior = previous[s][group]
            rows = rows_for(book, prior)
            resolve(rows, targets, cal)
            seq = tape if group == "primary" else tape[19:]
            z[group] = assess(
                seq, g["groups"][group], targets, rows, prior, reference[s][group]
            )
        if book:
            raise ValueError("missing turn")
    return finalize(out)
