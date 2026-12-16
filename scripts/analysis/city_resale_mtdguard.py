"""Apply publication-time consistency gates before peer voting and before intervention."""

from datetime import date

from . import city_resale_arrival as arrival
from .city_resale_firstdip import outside
from .city_resale_origintrace import apply
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def flags(q, end, prior):
    if q["reject"]:
        return "B"
    if q["extra"]:
        return "BC"
    adjacent = prior and (date.fromisoformat(end) - date.fromisoformat(prior)).days == 7
    return "PBCD" if adjacent and not q["prev_failed"] else "BCD"


def permissions(reports, checks):
    ends = {r["code"]: r["end"] for r in reports}
    if ends.keys() != checks.keys():
        raise ValueError("unmatched calendar")
    return {
        code: {k: flags(v, ends[code], ends.get(v["prev"])) for k, v in batch.items()}
        for code, batch in checks.items()
    }


def recast(prior, reports, allowed, arm):
    weekly = {r["code"]: r["cities"] for r in reports}
    items = []
    for r in prior:
        if r["source"] != "GJ":
            items.append(r)
            continue
        code = r["code"]
        vals = {k: (v[2], v[4]) for k, v in weekly[code].items()}
        keep = {k for k in vals if arm in allowed[code][k]}
        votes = arrival.votes(vals, keep)
        if arm == "B" and votes != r["votes"]:
            raise ValueError("original votes changed")
        items.append(dict(r, votes=votes))
    return items


def arrivals(panel, stage, cal, source, reports, allowed):
    decisions = {}
    for arm in "PBCD":
        recs = recast(source, reports, allowed, arm)
        tape = arrival.replay(panel, stage, cal, recs)
        decisions[arm] = {
            w["origin"]: {k for k, r in w["rows"].items() if "P" in r["actions"]}
            for w in tape
        }
    return decisions


def admissible(batch, allowed, k, arm):
    if not batch or not batch["old"]:
        return False
    return all(arm in allowed[batch[j]].get(k, "") for j in ("old", "now"))


def replay(g, kind, old, pace, allowed, decisions):
    tape = []
    for w in g["windows"]:
        t = w["origin"]
        batch = pace["batches"].get(t)
        views = {}
        for key in ("rows", "control") if kind == "turn" else ("rows",):
            data = old[key].get(t, {})
            keys = set(data)
            if kind == "arrival":
                for by in decisions.values():
                    keys.update(by[t])
            rows = views[key] = {}
            for k in sorted(keys):
                r = data.get(k, {})
                baseline = "P" in r.get("actions", "")

                def triggered(arm, r=r, k=k, baseline=baseline, t=t, batch=batch):
                    if kind == "arrival":
                        return k in decisions[arm][t]
                    keep = admissible(batch, allowed, k, arm)
                    if kind == "turn":
                        return r["policy"] or (r["volume"] and keep)
                    return baseline and keep

                act = "".join(a for a in "PBCD" if triggered(a))
                if ("B" in act) != baseline:
                    raise ValueError("original decision drift")
                if act or kind == "turn":
                    rows[k] = {"actions": act}
        cells = {k: apply(c, views["rows"].get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, **views, "cities": cells})
    return tape


def pressure(rows):
    return {
        name: summarize([r for r in rows if keep(r)], "P")
        for name, keep in (
            ("no_2022", lambda r: r["origin"][:4] != "2022"),
            ("no_2024", lambda r: r["origin"][:4] != "2024"),
            ("others", lambda r: r["city"] != "北京"),
            ("clean", lambda r: outside(r["origin"])),
        )
    }
