"""Compare fresh resale turnover reports with information known at the last issue."""

from collections import Counter
from datetime import date, timedelta
from statistics import median

from .city_direction import direction
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def votes(values, allowed):
    rates = {
        k: r
        for k, (a, r) in values.items()
        if k in allowed and a and a > 0 and r is not None
    }
    if len(rates) < 5:
        return {}
    out = {}
    for k, v in rates.items():
        others = median(q for j, q in rates.items() if k != j)
        raw = direction(v)
        out[k] = [raw, raw if direction(v - others) == raw else 0]
    return out


def prepare(editions, weekly, allowed):
    result = []
    for r in editions:
        code = r["code"]
        period = r.get("end", r["cover"])
        row = weekly[code]
        if row["source"] != r["source"] or period > r["ready"]:
            raise ValueError("unmatched week")
        result.append(
            {
                "code": code,
                "period": period,
                "ready": r["ready"],
                "source": r["source"],
                "vendor": r["vendor"],
                "votes": votes(row["cities"], allowed),
            }
        )
    return result


def choose(reports, early, late):
    lower = str(date.fromisoformat(early) - timedelta(days=14))
    fresh = {}
    old = {}
    for r in reports:
        end, ready = r["period"], r["ready"]
        if early < end <= ready < late:
            pool = fresh
        elif lower <= end <= ready < early:
            pool = old
        else:
            continue
        key = (r["source"], end)
        if key not in pool or (ready, r["code"]) > (
            pool[key]["ready"],
            pool[key]["code"],
        ):
            pool[key] = r
    types = {(r["source"], r["vendor"]) for r in fresh.values()}
    if not types:
        return None
    if len(types) > 1:
        return {"mixed": True}
    source, vendor = types.pop()

    def eligible(pool):
        return [
            v
            for _, v in sorted(pool.items())
            if (v["source"], v["vendor"]) == (source, vendor) and v["votes"]
        ]

    return {
        "mixed": False,
        "source": source,
        "vendor": vendor,
        "fresh": eligible(fresh),
        "old": eligible(old),
    }


def decisions(batch, prior, current):
    rows = {}
    if not batch or batch["mixed"]:
        return rows
    for k, a in current.items():
        papers = [r for r in batch["fresh"] if k in r["votes"]]
        if not papers:
            continue
        old = next((r for r in reversed(batch["old"]) if k in r["votes"]), None)
        h = direction(a)
        stable = h != 0 and h == direction(prior[k])

        def majority(j, city=k, side=h, items=papers):
            return 2 * sum(v["votes"][city][j] == -side for v in items) > len(items)

        flags = {
            "P": majority(1),
            "B": majority(0),
            "C": papers[-1]["votes"][k][1] == -h,
            "D": old is not None and old["votes"][k][1] == -h,
        }
        rows[k] = {
            "actions": "".join(a for a, yes in flags.items() if stable and yes),
            "source": batch["source"],
            "vendor": batch["vendor"],
            "stable": stable,
            "equal": stable and a == prior[k],
            "codes": [r["code"] for r in papers],
            "old": old["code"] if old else None,
        }
    return rows


def previous(panel, stage, i, w):
    if stage == "initial":
        early = panel["revision"]["windows"][i - 1]
        match(w, early)
    else:
        early = panel["initial"]["windows"][i]
        if early["origin"] != w["origin"] or early["issued_on"] >= w["issued_on"]:
            raise ValueError("not a same-target revision")
    return early


def replay(panel, stage, cal, reports):
    def calls(w):
        return {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}

    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        history(cal, w, 2 if stage == "initial" else 1)
        batch = None
        early = None
        rows = {}
        if i >= 20:
            early = previous(panel, stage, i, w)
            batch = choose(reports, early["issued_on"], w["issued_on"])
            rows = decisions(batch, calls(early), calls(w))
        cells = {}
        for k, c in w["cities"].items():
            info = rows.get(k)
            cells[k] = apply(c, info if info and info["actions"] else None)
        tape.append(
            {
                **{q: w[q] for q in CLOCK},
                "cities": cells,
                "rows": rows,
                "early": early,
                "mixed": bool(batch and batch["mixed"]),
            }
        )
    return tape


def audit(tape, keys):
    stats = {src: Counter() for src in ("BOC", "GJ")}
    for w in tape:
        for k in keys:
            r = w["rows"].get(k)
            if not r:
                continue
            c = stats[r["source"]]
            c["covered"] += 1
            if not r["stable"]:
                continue
            now = w["cities"][k]
            h = now["forecast_sign"]["A"]
            net = -h * now["observed_sign"]
            old = -h * w["early"]["cities"][k]["observed_sign"]
            c["stable"] += 1
            c["opportunity"] += int(net > 0)
            c["from_right"] += int(net > 0 and old < 0)
            c["from_wrong"] += int(net < 0 and old > 0)
            c["multi"] += int(len(r["codes"]) > 1)
            for tag, keep in (
                ("", True),
                ("equal_", r["equal"]),
                ("paired_", r["old"] is not None),
            ):
                if keep:
                    if tag:
                        c[tag + "n"] += 1
                        c[tag + "opportunity"] += int(net > 0)
                    for a in r["actions"]:
                        c[tag + a + "_n"] += 1
                        c[tag + a + "_net"] += net
    return {k: dict(v) for k, v in stats.items()}
