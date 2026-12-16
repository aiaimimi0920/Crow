"""Cross-check a change of market leadership against unaltered forecast votes."""

from collections import Counter

from .city_resale_flatfill import history
from .city_resale_tailfade import audit as fade_audit
from .city_resale_tailturn import POOLS
from .city_resale_yearmean import update


def poll(pool, signs, city, h):
    voters = pool - {city}
    return [sum(signs[k] == h for k in voters), len(voters)]


def choices(own, other, aligned):
    both = all(2 * x > n for x, n in (own, other))
    broad = all(4 * x > 3 * n for x, n in (own, other))
    return "".join(
        arm
        for arm, ok in zip(
            "PBCD",
            (
                both and aligned,
                both,
                aligned and 2 * own[0] > own[1],
                aligned and broad,
            ),
            strict=True,
        )
        if ok
    )


def decision(info, k, signs, pools):
    if not info:
        return None
    h = info["h"]
    if signs[k] != -h or "D" not in info["actions"]:
        raise ValueError("not a parent short-term follower")
    i = int(k in pools[1])
    a, b = [poll(pools[j], signs, k, h) for j in (i, 1 - i)]
    return dict(
        info,
        own=a,
        other=b,
        parent_actions=info["actions"],
        actions=choices(a, b, info["long"]),
    )


def replay(g, cal, lag):
    pools = [set(g["groups"][k]) for k in POOLS]
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        signs = {k: c["forecast_sign"]["J"] for k, c in w["cities"].items()}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            info = decision(c["tailfade"], k, signs, pools)
            if bool(info) != (f["D"] != f["A"]):
                raise ValueError("changed event set")
            flags = "PABCD" if f["A"] != f["J"] else ""
            if info:
                flags = info["actions"]
            r = update(c, flags)
            if r["forecast_pct"]["A"] != f["A"]:
                raise ValueError("changed anchor")
            cells[k] = dict(r, tailfade=info)
        tape.append({**w, "cities": cells})
    return tape


def events(rows, arm):
    count: Counter[str] = Counter()
    net: Counter[str] = Counter()
    for r in rows:
        if arm in r["actions"]:
            count[r["event"]] += 1
            net[r["event"]] += r["net"]
    return {
        "event_count": dict(count),
        "event_net": dict(net),
        "event_balance": sum((v > 0) - (v < 0) for v in net.values()),
        "without_april": sum(net.values()) - net["2023-04"],
    }


def audit(seq, members, cal):
    z = fade_audit(seq, members, cal)
    for arm in "PBCD":
        z[arm].update(events(z["ledger"], arm))
    return z
