"""Quarterly housing spread as a confirmation, never an unconditional flip."""

from collections import Counter

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_resale_distill_score import separated
from .city_resale_flatfill import history
from .city_resale_mortgagecost import snapshot
from .city_reversal_metrics import paired

ARMS = "WQHGDU"


def signal(info, lag, grain):
    if not info or not info[lag]:
        return 0
    diff = info["bp"] - info[lag]["bp"]
    return direction(diff) if abs(diff) > grain else 0


def confirm(leader, tick, rates):
    s = direction(leader)
    if not s or direction(tick - 1000) != -s:
        return dict.fromkeys(ARMS, leader)
    use = {"U": True}
    for k in "WHG":
        width = 2 if k == "W" else 1
        q = signal(rates[k], "prior", width) == s
        use[k] = q and signal(rates[k], "year", width) == s
        if k == "W":
            use["Q"] = q
    use["D"] = use["W"] and use["H"]
    return {k: -leader / 2 if use[k] else leader for k in ARMS}


def replay(windows, cal, lag, rates):
    seq = []
    for w in windows:
        m = history(cal, w, lag)[-1]
        at = w["issued_on"]
        vintage = {
            k: snapshot(book, w["origin"], at, "strict") for k, book in rates.items()
        }
        rows = {}
        for k, c in w["cities"].items():
            tick = cal[m][1][k]
            f = {a: c["forecast_pct"][a] for a in "NL"}
            f.update(confirm(f["L"], tick, vintage))
            signs = {a: direction(v) for a, v in f.items()}
            if len(set(map(bool, signs.values()))) != 1:
                raise ValueError("changed coverage")
            rows[k] = {
                "tick": tick,
                "forecast_pct": f,
                "forecast_sign": signs,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        seq.append(
            {
                "origin": w["origin"],
                "issued_on": at,
                "reference_month": w["reference_month"],
                "vintage": vintage,
                "cities": rows,
            }
        )
    return seq


def stress(seq):
    used = set()
    per_release = []
    moves = []
    exposure: Counter[str] = Counter()
    for w in seq:
        for k, c in w["cities"].items():
            if c["forecast_sign"]["W"] == c["forecast_sign"]["L"]:
                continue
            moves.append(c)
            r = w["vintage"]["W"]
            pair = (k, r["quarter"])
            if pair not in used:
                used.add(pair)
                per_release.append(c)
            net = int(hit(c, "W")) - int(hit(c, "L"))
            for source in (r, r["prior"], r["year"]):
                exposure[source["quarter"]] += net
    return {
        "once": paired(per_release, "W", "L"),
        "spaced": separated(seq, "W"),
        "outside_bj": paired(
            [c for w in seq for k, c in w["cities"].items() if k != "北京"], "W", "L"
        ),
        "by_report": dict(exposure),
        "without_report": paired(moves, "W", "L")["net"] - max([0, *exposure.values()]),
    }


def report(seq, members, prior):
    out = {}
    for tag, ws in (("all", seq), ("recent", seq[-70:])):
        part = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in ws]
        rows = [c for w in part for c in w["cities"].values()]
        stats = {a: scores(rows, a) for a in "NL" + ARMS}
        for k in "NL":
            if stats[k] != prior[tag]["scores"][k]:
                raise ValueError("benchmark mismatch")
        out[tag] = {
            "n": len(rows),
            "scores": stats,
            "pairs": {a: paired(rows, a, "L") for a in ARMS},
            "stress": stress(part),
        }
    return out


def passes(z, core):
    if not core:
        return z["all"]["pairs"]["W"]["net"] > 0
    for part in z.values():
        rows = part["scores"]
        for a in "NL":
            if (
                rows["W"]["hits"] <= rows[a]["hits"]
                or rows["W"]["mae_pp"] > rows[a]["mae_pp"]
            ):
                return False
    p = z["all"]["pairs"]
    h = z["all"]["stress"]
    return (
        all(p["W"]["net"] > p[k]["net"] for k in "HGU")
        and min(
            h["without_report"],
            *(h[k]["net"] for k in ("once", "spaced", "outside_bj")),
        )
        > 0
    )
