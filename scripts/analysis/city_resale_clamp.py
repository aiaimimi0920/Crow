"""Replicate the policy/price rule on a different tightening cycle."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_crest import market_limit
from .city_resale_edict import latest
from .city_resale_twins import audit as peer_audit
from .city_resale_twins import match, profile, score_matches
from .city_reversal_metrics import paired

ARMS = "NBDALFOMX"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in "DALF") + ("M-O",)


def calls(n, ticks, limit, at, new, old, incomplete):
    now = latest(new, at, expanded=True)
    lag = latest(new, at, expanded=True, delay=3)
    prior = latest(old, at, expanded=True)
    missing = latest(incomplete, at, expanded=True)
    if sum(bool(r) for r in (now, prior, missing)) > 1:
        raise ValueError("unexpected overlapping event samples")
    r = profile(n, ticks, limit, now, lag)
    p = r["p"]
    p["F"] = p["D"] if r["aligned"] else n
    del p["S"]
    for a, event in (("O", prior), ("X", missing)):
        p[a] = -n / 2 if r["big"] and event and event["sign"] == -r["s"] else n
    p["M"] = p["B"] if now else p["O"]
    if now:
        if p["D"] == n:
            r["reason"] = "same_or_flat"
        elif not r["aligned"]:
            r["reason"] = "not_aligned"
        elif not r["big"]:
            r["reason"] = "below_limit"
        else:
            r["reason"] = "trigger"
    return r


def replay(windows, clock, book, ids, train):
    own, peers, new, old, incomplete = book
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        issue = date.fromisoformat(at)
        limit = market_limit(peers, m, at)
        samples = {}
        for k, c in w["cities"].items():
            ticks = (
                prices(own, m, k, 12, at) if add_months(m, -11) >= min(own) else None
            )
            samples[k] = calls(
                c["forecast_pct"]["N"],
                ticks,
                limit,
                issue,
                new.get(k, ()),
                old.get(k, ()),
                incomplete.get(k, ()),
            )
        cells = {}
        for k, r in samples.items():
            cell = project(w["cities"][k], r["p"])
            if r["local"]:
                cell.update(exposed=r["local"], reason=r["reason"])
                if r["reason"] == "trigger":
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


def audit(rows):
    by = defaultdict(list)
    details = []
    for w in rows:
        for k, c in w["cities"].items():
            event = c.get("exposed")
            if not event:
                continue
            by["all"].append(c)
            by[c["reason"]].append(c)
            by[event["day"][:4]].append(c)
            details.append(
                {
                    "id": event["id"],
                    "origin": w["origin"],
                    "city": k,
                    "reason": c["reason"],
                    "n": c["forecast_sign"]["N"],
                    "actual": c["observed_sign"],
                }
            )
    return {
        **peer_audit(rows),
        "exposures": details,
        "reasons": {
            k: {"direct": paired(cs, "D", "N"), "selected": paired(cs, "B", "N")}
            for k, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "DALF":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    z = g["audit"]
    for year in ("2020", "2021"):
        checks["event_" + year] = (
            z["reasons"].get(year, {}).get("selected", {}).get("net", 0) > 0
        )
    checks["first"] = z["groups"].get("first", {}).get("net", 0) > 0
    group = z["strict"]
    checks["paired"] = (
        group["n"] == len(z["rows"]) and group["actual"] > group["control"]
    )
    return {}
