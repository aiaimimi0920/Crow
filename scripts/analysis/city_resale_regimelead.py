"""Matched positive regimes: only the full-model panel supplies down votes."""

from collections import Counter
from fractions import Fraction

from .city_direction_metrics import error
from .city_resale_flatfill import history
from .city_resale_rallyguard import strength
from .city_resale_regimefront import slow
from .city_resale_votesize import chance
from .city_resale_yearmean import update


def count(cities, keys, model):
    return [sum(cities[k]["forecast_sign"][model] < 0 for k in keys), len(keys)]


def breakdown(cities, main, matching, donors, k):
    pool = matching - {k}
    return {
        "matched": count(cities, pool, "J"),
        "prior": count(cities, pool, "L"),
        "full": count(cities, main - {k}, "J"),
        "donors": count(cities, pool & donors, "J"),
    }


def flags(votes, allowed):
    def majority(key):
        down, n = votes[key]
        return n >= 3 and 2 * down > n

    a = majority("matched")
    arms = (
        a and allowed,
        a,
        *(allowed and majority(k) for k in ("prior", "full", "donors")),
    )
    return "".join(k for k, ok in zip("PABCD", arms, strict=True) if ok)


def replay(g, original, cal, lag, pairs):
    main = set(g["groups"]["joint"])
    donors = set(g["groups"]["donors"])
    out = []
    for w, old in zip(g["windows"], original["windows"], strict=True):
        if any(w[j] != old[j] for j in ("origin", "issued_on", "reference_month")):
            raise ValueError("different model clocks")
        m = history(cal, w, lag)[-1]
        selected = {
            k for k in main if k in old["cities"] and slow(old["cities"][k]) > 0
        }
        cells = {}
        points = {}
        if selected:
            for i, pair in enumerate(pairs):
                a, b = (v[m] for v in pair)
                if max(a["public_by_day"], b["public_by_day"]) > w["issued_on"]:
                    raise ValueError("annual observation unavailable")
                points[i] = {
                    k: (v[1], v[1] - b["ticks"][k][1]) for k, v in a["ticks"].items()
                }
        for k, c in w["cities"].items():
            j = c["forecast_sign"]["J"]
            tag = ""
            stats = None
            if j > 0 and c["votes"] is not None:
                i = int(k not in main)
                stats = breakdown(w["cities"], main, selected, donors, k)
                if stats["matched"] != c["votes"][2 * i : 2 * i + 2]:
                    raise ValueError("different matched electorate")
                proof = strength(pairs[i], m, k, w["issued_on"], points[i])
                stats["allowed"] = proof["ready"] and not proof["up"]
                tag = flags(stats, stats["allowed"])
            prior = "C" if k in main else "B"
            if ("A" in tag) != (j > 0 and prior in c["flags"]):
                raise ValueError("different original majority")
            cells[k] = {**update(c, tag), "ballot": stats}
        out.append({**w, "cities": cells, "plans": {"selected": len(selected)}})
    return out


def audit(seq, members):
    changes: Counter = Counter()
    retained: Counter = Counter()
    loss = 0.0
    expected_n = expected_net = Fraction(0)
    ledger: dict[str, dict[str, int]] = {}
    for w in seq:
        for k in members:
            c = w["cities"][k]
            v = c["ballot"]
            if not v or not v["allowed"]:
                continue
            gain = -c["observed_sign"]
            down, n = v["full"]
            p = chance(n, down, v["matched"][1])
            expected_n += p
            expected_net += p * gain
            action = "P" in c["flags"]
            for a in "BC":
                if (a in c["flags"]) != action:
                    changes[a + ("_removed" if action else "_added")] += 1
            if not action:
                continue
            ledger.setdefault(w["origin"], {})[k] = gain
            if w["origin"][:4] not in ("2014", "2021", "2023"):
                retained.update(n=1, net=gain)
                loss += error(c, "P") - error(c, "J")
    actual = sum(sum(r.values()) for r in ledger.values())
    return {
        "ledger": ledger,
        "replacements": changes,
        "removed_years": retained,
        "remaining_loss_delta": loss,
        "expected_n": float(expected_n),
        "expected_net": float(expected_net),
        "actual_minus_expected": float(actual - expected_net),
    }


def shared(results, key):
    def events(g):
        ledger = g["audit"][key]["ledger"]
        return {
            (w["reference_month"], k)
            for w in g["windows"]
            for k in ledger.get(w["origin"], {})
        }

    return len(events(results["initial"]) & events(results["revision"]))
