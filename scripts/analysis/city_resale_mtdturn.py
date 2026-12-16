"""Keep missing confirmations distinct from measured negatives on first pullbacks."""

from collections import Counter, defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_firstdip as base
from .city_resale_mtdpace import editions
from .city_resale_opening_source import BY_CITY
from .city_resale_openingedge import bounds, observations
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def action(volume, policy):
    return {
        "volume": volume,
        "policy": policy,
        "actions": ("P" if volume or policy else "")
        + ("B" if volume else "")
        + ("C" if policy else "")
        + ("D" if volume and policy else ""),
    }


def measured(snapshot, w, k):
    if not snapshot:
        return None
    a, b = observations(snapshot, BY_CITY[k], w["origin"][:7], w["reference_month"])
    flags = bounds(a, b)
    return flags["edge"] if flags and flags["last"] >= 4 else None


def volume(a, b, checks, k):
    if not a or any(
        k not in r["cities"] or checks[r["code"]][k]["reject"] for r in (a, b)
    ):
        return None

    def point(r):
        total, yoy = r["cities"][k][:2]
        return total, int(r["end"][8:]), yoy

    old, new = point(a), point(b)
    return (2 * new[0] - 1) * old[1] > (2 * old[0] + 1) * new[1] and new[2] > old[2] + 1


def replay(g, cal, lag, inputs):
    reports, checks, pace, dip, opening, snapshots = inputs
    prior, donors = base.replay(g, cal, lag)
    tape = []
    for w in prior:
        t = w["origin"]
        a, b = editions(reports, t, w["issued_on"])
        view = snapshots.get(t[:7])
        out = {}
        for field in ("rows", "control"):
            if w[field] != dip[field].get(t, {}):
                raise ValueError("first dip mismatch")
            rows = out[field] = {}
            for k, orig in w[field].items():
                eligible = "P" in orig["actions"]
                signal = measured(view, w, k)
                ref = opening[field].get(t, {}).get(k)
                if (eligible and bool(signal)) != bool(ref and "P" in ref["actions"]):
                    raise ValueError("policy mismatch")
                if not eligible:
                    continue
                vol = volume(a, b, checks, k)
                frozen = pace["rows"].get(t, {}).get(k)
                if frozen and (
                    bool(vol) != ("P" in frozen["actions"])
                    or frozen["clean"] != (vol is not None)
                ):
                    raise ValueError("pace mismatch")
                rows[k] = action(vol, signal)
        cells = {k: apply(c, out["rows"].get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, **out, "cities": cells})
    return tape, donors


def audit(tape, keys, cal, control):
    z = base.audit(tape, keys, cal, control)
    for name in ("no_beijing", "no_table"):
        rows = [
            w
            for w in tape
            if name != "no_table" or w["reference_month"] not in ("2022-05", "2022-11")
        ]
        use = keys - {"北京"} if name == "no_beijing" else keys
        z["parts"][name] = base.audit(rows, use, cal, control)["parts"]["all"]
    counts = Counter()
    for w in tape:
        for k, r in w["control" if control else "rows"].items():
            if k in keys:
                present = ("V" if r["volume"] is not None else "") + (
                    "O" if r["policy"] is not None else ""
                )
                counts[present or "missing"] += 1
    z["measured"] = dict(counts)
    return z


def overlap(results):
    groups = defaultdict(list)
    for stage, z in results.items():
        for group in z["signal"]:
            for r in z["audit"][group]["ledger"]:
                if "P" in r["actions"]:
                    groups[r["city"]].append([r["origin"], stage, r["net"]])
    result = {}
    for k, rows in groups.items():
        months = set()
        price = set()
        for t, stage, _ in rows:
            origin = date.fromisoformat(t).replace(day=1)
            price.add(add_months(origin, -2 if stage == "initial" else -1))
            months.update(add_months(origin, j) for j in range(1, 7))
        result[k] = {
            "events": sorted(rows),
            "tables": len(price),
            "target_months": len(months),
        }
    return result
