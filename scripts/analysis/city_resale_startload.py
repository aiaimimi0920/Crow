"""Use residential starts and sales levels; never infer missing areas from rates."""

from collections import Counter

from .city_resale_bankrotation import periods
from .city_resale_flatfill import history
from .city_resale_yearmean import update
from .run_city_buyer_funds import latest


def register(records, sales):
    rows = {}
    for r in records:
        m = r["observation_month"]
        pub, levels = sales[m]
        start, rate = r["residential_supply"]["starts"]
        if pub != r["public_by_day"] or type(start) is not int or start <= 0:
            raise ValueError("invalid residential release")
        rows[m] = {
            "observation_month": m,
            "public_by_day": pub,
            "gap": start - levels[1] if levels else None,
            "faster": rate - r["residential_yoy_tenths"] > 1,
        }
    return rows


def snapshot(rows, origin, issued):
    now = latest(list(rows.values()), origin, issued)
    if now is None:
        return {"skip": "no_report", "flags": ""}
    m = now["observation_month"]
    prior = str(int(m[:4]) - 1)
    keys = [m] if m.endswith("-12") else [m, prior + "-12", prior + m[4:]]
    annual = max(
        (
            k
            for k, v in rows.items()
            if k.endswith("-12") and v["public_by_day"] < issued
        ),
        default=None,
    )
    visible = [
        rows[k]["gap"] if k in rows and rows[k]["public_by_day"] < issued else None
        for k in keys
    ]
    annual_gap = rows[annual]["gap"] if annual else None
    blocked = any(keys[-1] < cut <= m for cut in ("2023-04", "2024-02"))
    reason = None
    if blocked:
        reason = "basis"
    elif None in visible:
        reason = "missing"
    ytd = visible[0]
    rolling = None
    if not reason:
        rolling = ytd if len(keys) == 1 else ytd + visible[1] - visible[2]
    a = rolling is not None and rolling > len(keys)
    b = ytd is not None and ytd > 1
    c = annual_gap is not None and annual_gap > 1
    p = a and b
    arms = p, a, b, c, p and now["faster"]
    return {
        "keys": keys,
        "year": annual,
        "rolling": rolling,
        "ytd": ytd,
        "skip": reason,
        "flags": "".join(k for k, v in zip("PABCD", arms, strict=True) if v),
    }


def replay(g, cal, lag, rows):
    tape = []
    for w in g["windows"]:
        history(cal, w, lag)
        q = snapshot(rows, w["origin"], w["issued_on"])
        cells = {}
        for k, c in w["cities"].items():
            on = c["broad_stall"]
            cells[k] = {
                **update(c, q["flags"] if on else ""),
                "broad_stall": on,
                "support_key": c["support_key"],
            }
        tape.append({**w, "cities": cells, "startload": q})
    return tape


def audit(seq, members):
    counts: Counter = Counter()
    release: Counter = Counter()
    upper: Counter = Counter()
    quoted: Counter = Counter()
    actions = []
    for w in seq:
        q = w["startload"]
        year = w["origin"][:4]
        batch = 0
        for k in members:
            c = w["cities"][k]
            if not c["broad_stall"]:
                continue
            counts["eligible"] += 1
            if q["skip"]:
                counts[q["skip"]] += 1
                continue
            gain = -c["observed_sign"]
            counts["matched"] += 1
            batch += gain
            if "P" not in c["flags"]:
                continue
            counts["net"] += gain
            if year not in ("2019", "2021"):
                counts["other_years"] += gain
            if "other_targets" in periods(w):
                counts["outside"] += gain
            if w["chain"].get("skip") == "history":
                counts["early"] += gain
                counts["early_n"] += 1
            for m in q["keys"]:
                release[m] += gain
            actions.append([w["origin"], k, gain, q["keys"]])
        if batch > 0:
            upper[year] += batch
            if "skip" not in w["chain"]:
                quoted[year] += batch
    return {
        "counts": counts,
        "by_input": release,
        "drop_one": counts["net"] - max([0, *release.values()]),
        "ledger": actions,
        "oracle": dict(upper),
        "oracle_also_quoted": dict(quoted),
    }
