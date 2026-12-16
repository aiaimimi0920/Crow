"""Keep the original forecast intact when a market-wide panel rejects a switch."""

from collections import Counter, defaultdict
from math import fsum

from .city_direction import direction
from .city_direction_metrics import error, hit
from .city_fold_harness import project
from .city_resale_churn import draws, switches
from .city_resale_era import robust
from .city_resale_reserve import changes

ARMS = "NBDFGRH"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:]) + ("G-F",)


def decide(n, prior, local, remote):
    if direction(n) * direction(prior) != -1:
        raise ValueError("not a strict reversal")
    pool = local + remote
    if len(pool) != 67:
        raise ValueError("incomplete peers")
    b, f, r = robust(pool), robust(local), robust(remote)
    p = {
        "N": n,
        "B": prior if b else n,
        "D": -n / 2 if b else n,
        "F": -n / 2 if f else n,
        "G": prior if f else n,
        "R": -n / 2 if r else n,
        "H": prior,
    }
    counts = Counter(pool)
    chance = {
        k: draws(tuple(counts[i] for i in range(-2, 3)), k)["B"] for k in (16, 51)
    }
    return p, chance


def replay(windows, clock, book, ids, train):
    data, (own, remote) = book
    stage, seq, prior = data
    panel = prior["simple" if windows is prior["current"] else "joint"]
    base = {w["origin"]: w["cities"] for w in panel}
    earlier = {w["origin"]: w for w in seq["initial"]}
    keys = remote[min(remote)]["ticks"].keys()
    if keys & ids.keys() or len(keys) + len(ids) != 68:
        raise ValueError("unexpected panel")
    rows = []
    for w, old, now in switches(windows, data, ids):
        t = w["origin"]
        cells = {}
        if stage == "revision":
            home = changes(own, ids, earlier[t], clock[t])
            away = changes(remote, keys, earlier[t], clock[t])
        for k, c in w["cities"].items():
            s = now[k]
            n = c["forecast_pct"]["N"]
            p, chance = dict.fromkeys(ARMS, n), None
            if stage == "revision" and old[k] * s < 0:
                local = [s * v for j, v in home.items() if j != k]
                p, chance = decide(
                    n,
                    base[t][k]["forecast_pct"]["N"],
                    local,
                    [s * v for v in away.values()],
                )
            cells[k] = {**project(c, p), "chance": chance}
        rows.append({"origin": t, "cities": cells})
    return rows


def costs(cells):
    def total(arm):
        return fsum(error(c, arm) - error(c, "N") for c in cells)

    return {
        "n": len(cells),
        "initial_abs": fsum(abs(c["forecast_pct"]["H"]) for c in cells),
        "updated_abs": fsum(abs(c["forecast_pct"]["N"]) for c in cells),
        "B-N": total("B"),
        "D-N": total("D"),
        "B-D": total("B") - total("D"),
    }


def audit(rows):
    by = defaultdict(list)
    city = Counter()
    monthly = []
    switches = []
    for w in rows:
        net = 0
        count = 0
        for k, c in w["cities"].items():
            if not c.get("chance"):
                continue
            switches.append(c)
            if c["forecast_sign"]["B"] == c["forecast_sign"]["N"]:
                continue
            gain = int(hit(c, "B")) - int(hit(c, "N"))
            by[str(gain)].append(c)
            net += gain
            city[k] += gain
            count += 1
        monthly.append([w["origin"], count, net])

    def omit(length):
        gains = [net for _, _, net in monthly]
        return sum(gains) - max(
            sum(gains[i : i + length]) for i in range(len(gains) - length + 1)
        )

    return {
        "by_effect": {k: costs(v) for k, v in by.items()},
        "random": {
            size: {
                "n": fsum(c["chance"][size] for c in switches),
                "net": fsum(
                    -c["chance"][size] * c["forecast_sign"]["N"] * c["observed_sign"]
                    for c in switches
                ),
            }
            for size in (16, 51)
        },
        "months": [row for row in monthly if row[1]],
        "equal_month_gain": fsum(net / n if n else 0 for _, n, net in monthly)
        / len(rows),
        "omit_city": sum(city.values()) - max(city.values(), default=0),
        "omit_month": omit(1),
        "omit_six": omit(6),
    }


def extra_checks(stats, transfer, checks):
    for name, panel in (stats | transfer).items():
        for period in ("all", "recent"):
            section = panel[period]
            for a, b in (("B", "D"), ("G", "F")):
                if any(
                    section["scores"][a][field] != section["scores"][b][field]
                    for field in ("hits", "up_recall", "down_recall", "directional_n")
                ):
                    raise ValueError("magnitude changed direction")
        g = panel["all"]["scores"]
        checks[name + "_vs_FD"] = (
            g["B"]["hits"] >= g["F"]["hits"] and g["B"]["mae_pp"] <= g["D"]["mae_pp"]
        )
    return {}
