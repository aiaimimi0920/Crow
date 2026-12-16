"""Separate model-dependent opportunity selection from the local price path."""

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from .city_direction import direction
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_originclock import signal
from .city_resale_originpulse import source
from .city_resale_votetwin import CLOCK
from .run_city_early_cross import cold


def local(n, prices):
    if len(prices) != 4 or not n:
        raise ValueError("need a direction and two consecutive quarters")
    old, now = [direction(cold(prices[i : i + 3])) * n for i in (0, 1)]
    if now == 1:
        return "PB" if old == 1 else "BC" if old == -1 else "B"
    return "D" if now == -1 else ""


def replay(panel, cal, stage, paths):
    tape = []
    initial = stage == "initial"
    for i, w in enumerate(panel[stage]["windows"]):
        days = history(cal, w, 2 if initial else 1)
        days.insert(0, add_months(days[0], -1))
        cells = {}
        for k, c in w["cities"].items():
            info = None
            if i >= 19 + int(initial):
                p = paths[stage][w["origin"], k]
                n = p["N"]
                if n and all(p[a] == -n for a in "UXZBLJA"):
                    if any(str(cal[d][0]) > w["issued_on"] for d in days):
                        raise ValueError("unpublished local observation")
                    prices = [cal[d][1][k] for d in days]
                    info = {"prices": prices, "actions": local(n, prices)}
            cells[k] = trace.apply(c, info)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def index(book, group, stage, windows):
    section = "results" if group == "joint" else "transfer"
    z = book[stage][section][group]["all"]
    calls = {}
    for (t, values), w in zip(z["audit"]["ledger"], windows[19:], strict=True):
        if t != w["origin"] or t in calls:
            raise ValueError("unmatched signature")
        calls[t] = {
            k: {"N": direction(n), "U": direction(u)} for k, (n, u) in values.items()
        }
    return calls


def cohort(panel, book, reports, group):
    first, rev = [panel[s]["windows"] for s in ("initial", "revision")]
    a = index(book, group, "initial", first)
    b = index(book, group, "revision", rev)
    members = set(panel["initial"]["groups"]["joint" if group == "market52" else group])
    rows = []
    for i in range(20, len(first)):
        w, earlier = first[i], rev[i - 1]
        match(w, earlier)
        t, prev = w["origin"], earlier["origin"]
        if any(c.keys() != members for c in (a[t], b[prev], a[prev])):
            raise ValueError("unbalanced comparison")
        votes, published = signal(reports, w)
        for k in sorted(members):
            now, old = a[t][k], b[prev][k]
            prior = a[prev][k]["N"]
            if (
                source(now, old, prior, votes) == "fund"
                and old["U"] == old["N"] == now["N"]
            ):
                rows.append(
                    {"city": k, "origin": t, "side": now["N"], "released": published}
                )
    by_origin = {w["origin"]: w["cities"] for w in first}
    for r in rows:
        r["net"] = r["side"] * by_origin[r["origin"]][r["city"]]["observed_sign"]
    return rows


def contrast(left, right, key):
    common = set(map(key, left)) & set(map(key, right))

    def summary(rows):
        shared = [r for r in rows if key(r) in common]
        return {
            "n": len(rows),
            "net": sum(r["net"] for r in rows),
            "common_n": len(shared),
            "common_net": sum(r["net"] for r in shared),
            "only_net": sum(r["net"] for r in rows if key(r) not in common),
        }

    return {"keys": len(common), "left": summary(left), "right": summary(right)}


def compare(panel, book, reports):
    names = ("joint", "market52", "market16")
    cohorts = {k: cohort(panel, book, reports, k) for k in names}
    main, simple, other = (cohorts[k] for k in names)
    return {
        "ledger": cohorts,
        "city": contrast(main, simple, lambda r: (r["origin"], r["city"])),
        "market": contrast(main, other, lambda r: (r["origin"], r["side"])),
        "simple_market": contrast(simple, other, lambda r: (r["origin"], r["side"])),
    }
