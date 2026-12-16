"""Protect strong local markets against a national construction overhang."""

from collections import Counter
from math import fsum
from statistics import median

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def strength(panel, issued, members, city):
    if panel["public_by_day"] > issued or panel["ticks"].keys() != set(members):
        raise ValueError("unavailable local prices")
    data = panel["ticks"]
    own = data[city][1]
    ref = median(v[1] for k, v in data.items() if k != city)
    return {"own": own, "others": ref, "strong": own > 1000 and own > ref + 1}


def flags(new, resale):
    return "".join(
        k
        for k, protect in (
            ("P", new and resale),
            ("A", False),
            ("B", new),
            ("C", resale),
            ("D", new or resale),
        )
        if not protect
    )


def replay(g, base, cal, lag, markets):
    tape = []
    if g["groups"] != base["groups"]:
        raise ValueError("different annual groups")
    pools = [g["groups"][k] for k in ("joint", "market16")]
    for w, old in zip(g["windows"], base["windows"], strict=True):
        m = history(cal, w, lag)[-1]
        if any(
            w[k] != old[k] for k in ("origin", "issued_on", "reference_month", "annual")
        ):
            raise ValueError("different annual clock")
        cells = {}
        for k, c in w["cities"].items():
            anchor = old["cities"][k]
            if any(c["forecast_pct"][a] != anchor["forecast_pct"][a] for a in "NLJ"):
                raise ValueError("different original forecasts")
            evidence = None
            actions = ""
            if "P" in anchor["flags"]:
                i = int(k in pools[1])
                resale, new = (
                    strength(book[m], w["issued_on"], pools[i], k)
                    for book in markets[i]
                )
                evidence = {"new": new, "resale": resale}
                actions = flags(new["strong"], resale["strong"])
            result = update(c, actions)
            if result["forecast_pct"]["A"] != anchor["forecast_pct"]["P"]:
                raise ValueError("different annual action")
            cells[k] = {**result, "local_load": evidence}
        tape.append({**w, "cities": cells})
    return tape


def comparison(seq, members):
    counts: Counter = Counter()
    reports: Counter = Counter()
    expected = []
    seen = set()
    ledger = []
    for w in seq:
        active = [
            (k, w["cities"][k]) for k in members if "A" in w["cities"][k]["flags"]
        ]
        if not active:
            continue
        report = w["annual"]["report"]
        protected = [(k, c) for k, c in active if "P" not in c["flags"]]
        expected.append(
            len(protected) * sum(c["observed_sign"] for _, c in active) / len(active)
        )
        for k, c in protected:
            y = c["observed_sign"]
            counts.update(net=y, saved=int(y > 0), missed=int(y < 0))
            reports[report] += y
            if (k, report) not in seen:
                seen.add((k, report))
                counts.update(first=y, first_n=1)
            ledger.append([w["reference_month"], k, report, y])
    return {
        "counts": counts,
        "reports": reports,
        "drop": counts["net"] - max([0, *reports.values()]),
        "expected": fsum(expected),
        "ledger": ledger,
    }


def no_worse(z, strict):
    for tag in ("all", "recent"):
        p, a = (z[tag]["scores"][arm] for arm in "PA")
        if (
            p["hits"] < a["hits"] + int(strict and tag == "all")
            or p["mae_pp"] > a["mae_pp"]
        ):
            return False
    return True
