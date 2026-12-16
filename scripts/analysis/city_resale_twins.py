"""Evaluate extreme price runs at local policy events and match same-month peers."""

from collections import defaultdict
from datetime import date
from math import prod
from statistics import mean

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_crest import YEAR, market_limit
from .city_resale_edict import latest
from .city_reversal_metrics import paired

ARMS = "NBDSALF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def profile(n, ticks, limit, event, lag):
    s = direction(n)
    out = {
        "p": dict.fromkeys(ARMS, n),
        "s": s,
        "local": event,
        "aligned": False,
        "big": False,
    }
    if not s:
        return out

    def opposite(r):
        return r and r["sign"] == -s

    if opposite(event):
        out["p"]["D"] = -n / 2
    if ticks is None:
        return out
    first, last = prod(ticks[:6]), prod(ticks[6:])
    delta = first * last - YEAR
    if delta * s <= 0:
        return out
    out["aligned"] = True
    out["features"] = (
        delta,
        (last - 10**18) * 10**18,
        (prod(ticks[-3:]) - 10**9) * 10**27,
    )
    if limit is None or abs(delta) <= limit:
        return out
    out["big"] = True
    out["p"]["F"] = -n / 2
    if opposite(lag):
        out["p"]["L"] = -n / 2
    if opposite(event):
        out["p"]["B"] = -n / 2
        if event["effective"]:
            out["p"]["S"] = -n / 2
        if (last - first) * s < 0:
            out["p"]["A"] = -n / 2
    return out


def match(samples, k, *, strict):
    c = samples[k]
    peers = []
    for j, r in samples.items():
        if (
            j == k
            or r["local"]
            or r["s"] != c["s"]
            or not r["aligned"]
            or (strict and not r["big"])
        ):
            continue
        distance = sum(
            abs(a - b) for a, b in zip(c["features"], r["features"], strict=True)
        )
        peers.append((distance, j))
    return [j for _, j in sorted(peers)[:3]]


def replay(windows, clock, book, ids, train):
    own, peers, events = book
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        limit = market_limit(peers, m, at)
        samples = {}
        for k, c in w["cities"].items():
            records = events.get(k, ())
            current = latest(records, date.fromisoformat(at), expanded=True)
            lag = latest(records, date.fromisoformat(at), expanded=True, delay=3)
            ticks = (
                prices(own, m, k, 12, at) if add_months(m, -11) >= min(own) else None
            )
            samples[k] = profile(c["forecast_pct"]["N"], ticks, limit, current, lag)
        cells = {}
        for k, r in samples.items():
            p = r["p"]
            cell = project(w["cities"][k], p)
            if p["B"] != p["N"]:
                cell["policy"] = r["local"]
                cell["matches"] = {
                    a: match(samples, k, strict=a == "strict")
                    for a in ("strict", "broad")
                }
            cells[k] = cell
        rows.append({"origin": w["origin"], "cities": cells})
    for row in rows:
        score_matches(row["cities"])
    return rows


def net(c):
    return int(c["observed_sign"] == -c["forecast_sign"]["N"]) - int(hit(c, "N"))


def score_matches(cells):
    # Freeze all calls and peer names before scoring, but before slicing by panel.
    for c in cells.values():
        if "matches" in c:
            c["controls"] = {
                a: {j: net(cells[j]) for j in js} for a, js in c["matches"].items()
            }


def audit(rows):
    by = defaultdict(list)
    events = defaultdict(list)
    matches = []
    for w in rows:
        t = w["origin"][:7]
        for k, c in w["cities"].items():
            r = c.get("policy")
            if not r:
                continue
            if not events[r["id"]]:
                by["first"].append(c)
            events[r["id"]].append(c)
            by["ease" if r["sign"] > 0 else "tight"].append(c)
            if k != "北京":
                by["outside"].append(c)
            if t[:4] != "2017":
                by["other_years"].append(c)
            if r["effective"]:
                by["dated"].append(c)
            matches.append(
                {
                    "t": t,
                    "k": k,
                    "id": r["id"],
                    "net": net(c),
                    **c["controls"],
                }
            )

    def compare(a):
        shared = [r for r in matches if r[a]]
        return {
            "n": len(shared),
            "actual": sum(r["net"] for r in shared),
            "control": sum(mean(r[a].values()) for r in shared),
        }

    return {
        "groups": {k: paired(cs, "B", "N") for k, cs in by.items()},
        "events": {k: paired(cs, "B", "N") for k, cs in events.items()},
        "rows": matches,
        "strict": compare("strict"),
        "broad": compare("broad"),
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    z = g["audit"]
    for k in ("ease", "outside", "other_years", "first", "dated"):
        checks[k] = z["groups"].get(k, {}).get("net", 0) > 0
    match = z["strict"]
    checks["paired"] = (
        match["n"] == len(z["rows"]) and match["actual"] > match["control"]
    )
    return {}
