"""Replay missing donor vintages without changing the scoring population."""

from datetime import date
from math import fsum

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_latchtransfer import accepts, eligible, lesson, settle
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK

CUTS = ("all", "2014", "2021", "2023", "2014+2021")


def collect(panel, raw, cal):
    archive = []
    flow = {}
    for s, g in panel.items():
        donors = set(g["groups"]["donors"])
        if len(donors) != 36 or donors & set(g["groups"]["market16"]):
            raise ValueError("donor set")
        flow[s] = {}
        for w in g["windows"]:
            history(cal, w, 2 if s == "initial" else 1)
            t = w["origin"]
            rows = raw[s]["rows"].get(t, {})
            if not rows:
                continue
            pools = flow[s][t] = {}
            for tag in ("donors", "market16", "primary", "external"):
                left = [
                    rows[k]
                    for k in g["groups"][tag]
                    if k in rows and rows[k]["full"] == -1
                ]
                if not left:
                    continue
                ok = [r for r in left if eligible(r)]
                pools[tag] = [
                    len(left),
                    len(ok),
                    sum(r["T"] > 0 for r in ok),
                    sum(min(r["A"], r["L"]) > 0 for r in ok),
                ]
            if not pools:
                del flow[s][t]
            batch = {
                k: r
                for k, r in rows.items()
                if k in donors and eligible(r) and r["T"] > 0
            }
            if batch:
                archive.append(
                    (
                        w["issued_on"],
                        s,
                        date.fromisoformat(t).replace(day=1),
                        w["reference_month"],
                        batch,
                    )
                )
    return sorted(archive), flow


def mature(archive, cal, end, issue):
    available = []
    for stamp, s, m, ref, rows in archive:
        if stamp >= str(issue):
            break
        months = settle(cal, m, end, issue)
        if months:
            available.append((s, m, ref, lesson(cal, months, rows, "T")))
    return available


def rebuild(batches, excluded):
    result = {}
    resume = None
    for stage, m, ref, info in batches:
        if str(m.year) in excluded or ref in result or (resume and m < resume):
            continue
        result[ref] = {"stage": stage, "origin": str(m)[:7], **info}
        resume = add_months(m, 6)
    return result


def trials(batches):
    years = {str(m.year) for _, m, _, _ in batches}
    pools = {
        cut: rebuild(batches, set(cut.split("+"))) for cut in sorted(years.union(CUTS))
    }
    gates = {cut: accepts(b, False) for cut, b in pools.items()}
    gates["stable"] = gates["all"] and all(gates[y] for y in years)
    return {"lessons": pools, "accept": gates}


def decide(old, pair):
    same = pair["same"]["accept"]["all"]
    both = pair["both"]["accept"]
    return "".join(
        a
        for a, v in zip("PBCD", (both["stable"], both["all"], same, False), strict=True)
        if old or v
    )


def replay(g, cal, stage, archive, raw, prior):
    tape = []
    traces = {}
    simple = set(g["groups"]["market16"])
    for w in g["windows"]:
        t = w["origin"]
        before = prior["rows"].get(t, {})
        old = {k for k, r in before.items() if "B" in r["actions"]}
        targets = {
            k
            for k, r in raw.get(t, {}).items()
            if k in simple and eligible(r) and "B" in r["actions"]
        }
        flags = {k: {"actions": "PBCD", "target": False} for k in sorted(old)}
        if targets:
            end = history(cal, w, 2 if stage == "initial" else 1)[-1]
            batch = mature(archive, cal, end, date.fromisoformat(w["issued_on"]))
            p = traces[t] = {
                "same": trials([b for b in batch if b[0] == stage]),
                "both": trials(batch),
            }
            for k in sorted(targets):
                flags[k] = {"actions": decide(k in old, p), "target": True}
        if set(flags) != set(before) or any(
            ("C" in flags[k]["actions"]) != ("P" in r["actions"])
            or ("C" in r["actions"])
            != (k in targets and traces[t]["same"]["accept"]["all"])
            for k, r in before.items()
        ):
            raise ValueError("changed historical actions")
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": flags,
                "cities": {k: apply(c, flags.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape, traces


def metrics(seq, n):
    return {
        "n": len(seq),
        "net": sum(r["net"] for r in seq),
        "mae_change_pp": fsum(r["delta"] for r in seq) / n,
    }


def sensitivity(z):
    rows = z["audit"]["market16"]["ledger"]
    n = z["loss"]["market16"]["all"]["P"]["n"]
    old = [r for r in rows if "D" in r["actions"]]
    result = {}
    for mode in ("same", "both"):
        result[mode] = {}
        for key in (*CUTS, "stable"):
            single = [
                r
                for r in rows
                if r["target"] and z["training"][r["origin"]][mode]["accept"][key]
            ]
            added = [r for r in single if "D" not in r["actions"]]
            overlap = [r for r in single if "D" in r["actions"]]
            result[mode][key] = {
                k: metrics(v, n)
                for k, v in (
                    ("transfer", single),
                    ("shared", overlap),
                    ("added", added),
                    ("union", old + added),
                )
            }
    return result
