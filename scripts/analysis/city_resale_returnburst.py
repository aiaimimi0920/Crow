"""Distinguish a shared return from a shared change in local momentum."""

from . import city_resale_dualorigin as union
from . import city_resale_majorityshift as previous
from .city_fold_harness import project
from .city_resale_dualvote import snapshot

ARMS = previous.ARMS
PAIRS = previous.PAIRS
extra_checks = previous.extra_checks
KNOWN = {"2015-09-12", "2019-12-12"}


def veto(old, now, k):
    side = now[k][0]
    if not side or old[k][0] != -side:
        raise ValueError("not a reversal")
    opposite = [u for u in now if u != k and old[u][0] == -side]
    flips = [u for u in opposite if now[u][0] == side]

    def returning(u):
        return old[u][1] == now[u][1] == side

    own = returning(k)
    count = sum(map(returning, flips))
    same = sum(old[u][1] == now[u][1] != 0 for u in flips)
    n = len(flips)
    strong = 2 * count > n + 1
    return {
        "B": own and strong,
        "C": own and 2 * count > n,
        "Y": own and count > 0,
        "P": own and 2 * same > n + 1,
        "H": strong,
        "R": own and 2 * count > len(opposite) + 1,
    }


def replay(windows, clock, book, ids, train):
    _, (pair, _) = book
    out = []
    prev = {}
    for w in union.replay(windows, clock, book, ids, train):
        t = w["origin"]
        local = snapshot(pair[0], clock[t], ids)
        now = {
            k: (c["forecast_sign"]["N"], local[k][0]) for k, c in w["cities"].items()
        }
        batch = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            p = dict.fromkeys(ARMS, f["B"])
            p.update(N=f["N"], D=f["D"])
            if c["source_pair"]:
                p.update({a: f["N"] for a, stop in veto(prev, now, k).items() if stop})
            batch[k] = project(c, p)
        out.append({"origin": t, "cities": batch})
        prev = now
    return out


def audit(rows):
    result = previous.audit(rows)
    result["excluding_known_net"] = sum(
        v["net"] for t, v in result["removed"].items() if t not in KNOWN
    )
    return result


def verify(initial):
    previous.verify(initial)
    initial["checks"]["transfer_excluding_two_dates"] = (
        initial["transfer"]["market52"]["all"]["audit"]["excluding_known_net"] > 0
    )
