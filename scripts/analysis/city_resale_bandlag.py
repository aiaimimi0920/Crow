"""Fixed three-release confirmation and a matched decomposition of the old oracle."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_bandrelay import outcome
from .city_resale_bandwait import first
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def confirm(old, rows):
    if old["event"] is None:
        return None
    h = -old["forecast_sign"]["J"]
    b = old["event"]["index"]
    pair = outcome(rows[1:], b, h)
    if pair is None or not pair[0]:
        return None
    early = any(first(rows[:end], h) is not None for end in (2, 3))
    return {"side": h, "retreat": pair[1], "early": early}


def flags(j, e):
    if not e or e["side"] != -j:
        return ""
    return "P" + ("B" if e["retreat"] else "A") + ("C" if e["early"] else "D")


def replay(g, cal, lag, bands):
    tape = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-3, 1)]
        old = None
        if i >= 22:
            old = g["windows"][i - 3]
            if (
                old["reference_month"] != str(dates[0])[:7]
                or old["issued_on"] >= w["issued_on"]
                or any(str(cal[d][0]) > w["issued_on"] for d in dates)
            ):
                raise ValueError("unmatched confirmation clock")
        cells = {}
        for k, c in w["cities"].items():
            e = None
            if old is not None:
                e = confirm(old["cities"][k], [bands[d][k] for d in dates])
            cells[k] = {**update(c, flags(c["forecast_sign"]["J"], e)), "lagged": e}
        tape.append({**w, "cities": cells, "plans": {"prior": old and old["origin"]}})
    return tape


def parts(cal, t, k, h):
    """Three disjoint triples. Never called by replay."""
    out = {}
    for j, tag in enumerate(("leaving", "shared", "entering")):
        v = prod(cal[add_months(t, 3 * j + a)][1][k] for a in (1, 2, 3))
        out[tag] = h * ((v > 10**9) - (v < 10**9))
    return out


def bridge(old, tape, members, bands, cal, prior):
    groups: dict[str, Counter] = {
        tag: Counter() for tag in ("censored", "absorbed", "flat", "open")
    }
    pool: Counter = Counter()
    for i, w in enumerate(old):
        m = date.fromisoformat(w["reference_month"] + "-01")
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k in members:
            c = w["cities"][k]
            if "A" not in c["flags"]:
                continue
            pool["actions"] += 1
            r = [bands[add_months(m, a)][k] for a in (1, 2, 3)]
            side = -c["forecast_sign"]["J"]
            result = outcome(r, c["event"]["index"], side)
            now = tape[i + 3]["cities"][k] if i + 3 < len(tape) else None
            followed = result is not None and result[0]
            if now and bool(now["lagged"]) != followed:
                raise ValueError("confirmation disagrees with original event")
            if not followed:
                continue
            old_net = side * c["observed_sign"]
            pool.update(follow=1, net_follow=old_net)
            if now is None:
                groups["censored"].update(n=1, old_net=old_net)
                continue
            j = now["forecast_sign"]["J"]
            tag = {0: "flat", 1: "absorbed", -1: "open"}[side * j]
            new_net = side * now["observed_sign"]
            groups[tag].update(
                n=1,
                old_net=old_net,
                new_net=new_net,
                lost=int(new_net < old_net),
                gained=int(new_net > old_net),
                **parts(cal, t, k, side),
            )
    if (
        pool["actions"] != prior.get("n", 0) + prior.get("missing", 0)
        or pool["follow"] != prior.get("follow", 0)
        or pool["net_follow"] != prior.get("net_follow", 0)
    ):
        raise ValueError("different original cohort")
    return {"original": pool, **groups}
