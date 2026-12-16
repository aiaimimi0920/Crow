"""Post-hoc attribution: one vote from a majority versus matched sampling."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_rallyguard import strength
from .city_resale_votesize import chance
from .city_resale_yearmean import update
from .city_reversal_metrics import paired
from .run_city_resale_bloctest import pressure


def flags(n, down, allowed, matched):
    if not allowed:
        return ""
    edge = down - n // 2
    if not matched:
        return "D" if edge >= 0 else ""
    likely = 4 * chance(n, down, matched) >= 1
    yes = edge >= 0, edge > 0, edge >= -1, likely, edge >= 0
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def replay(g, prior, cal, pairs, lag):
    main = set(g["groups"]["joint"])
    tape = []
    for i, (w, b) in enumerate(zip(g["windows"], prior["windows"], strict=True)):
        if any(w[a] != b[a] for a in ("origin", "reference_month", "issued_on")):
            raise ValueError("unmatched early-warning clocks")
        m = history(cal, w, lag)[-1]
        cells = {}
        proof = {}
        falling = {
            k
            for k, c in w["cities"].items()
            if k in main and c["forecast_sign"]["J"] < 0
        }
        if i >= 19 and add_months(m, -11) >= min(pairs[0][0]):
            for pair in pairs:
                r, new = [v[m] for v in pair]
                if max(r["public_by_day"], new["public_by_day"]) > w["issued_on"]:
                    raise ValueError("unavailable new-home table")
                pts = {
                    k: (v[1], v[1] - new["ticks"][k][1]) for k, v in r["ticks"].items()
                }
                for k in pts:
                    if w["cities"][k]["forecast_sign"]["J"] > 0:
                        proof[k] = strength(pair, m, k, w["issued_on"], pts)
        for k, c in w["cities"].items():
            j = c["forecast_sign"]["J"]
            old = b["cities"][k]
            if any(c[f]["J"] != old[f]["J"] for f in ("forecast_pct", "forecast_sign")):
                raise ValueError("unmatched baseline")
            tag = ""
            if k in proof:
                n = len(main - {k})
                allowed = proof[k]["ready"] and not proof[k]["up"]
                row = c["ballot"]
                if row and (
                    row["full"] != [len(falling), n] or row["allowed"] != allowed
                ):
                    raise ValueError("unmatched voter count or protection")
                tag = flags(n, len(falling), allowed, row["matched"][1] if row else 0)
            if ("A" in tag) != ("C" in c["flags"]):
                raise ValueError("strict majority changed")
            earlier = old["forecast_sign"]["B"] != j
            result = update(c, tag)
            for field in ("forecast_pct", "forecast_sign"):
                f = result[field]
                if earlier and (j != 1 or old["forecast_sign"]["B"] != -1):
                    raise ValueError("unexpected old intervention")
                f["U"] = old[field]["B"] if earlier else f["P"]
                if "P" in tag and earlier and f["U"] != f["P"]:
                    raise ValueError("inconsistent union prediction")
            cells[k] = {**result, "earlier": earlier}
        tape.append({**w, "cities": cells, "plans": {"down": len(falling)}})
    return tape


def audit(seq, keys, cal):
    rows = [{**w, "cities": {k: w["cities"][k] for k in keys}} for w in seq]
    tally: Counter = Counter()
    events: dict[str, dict[str, list]] = {}
    for w in rows:
        t = date.fromisoformat(w["origin"]).replace(day=1)
        for k, c in w["cities"].items():
            p = "P" in c["flags"]
            gain = -c["observed_sign"]
            if p != ("C" in c["flags"]):
                tally["sampling_diff"] += 1
            if "D" in c["flags"] and not p:
                tally.update(extra=1, extra_net=gain)
            if c["earlier"]:
                tally["overlap" if p else "old_only"] += 1
            if not p:
                continue
            ticks = [cal[add_months(t, j)][1][k] for j in range(1, 7)]
            robust = prod(2 * v + 1 for v in ticks) < 2000**6
            events.setdefault(w["reference_month"], {})[k] = [gain, robust]
            tally["robust"] += int(robust)
            if w["origin"][:4] not in ("2014", "2021"):
                tally.update(rest=1, rest_net=gain)
    return {
        "events": events,
        "tally": tally,
        "union": paired([c for w in rows for c in w["cities"].values()], "U", "J"),
        "union_pressure": pressure(rows, "U", "J"),
    }


def shared(results, key):
    def ids(g):
        return {(m, k) for m, row in g["audit"][key]["events"].items() for k in row}

    return len(ids(results["initial"]) & ids(results["revision"]))
