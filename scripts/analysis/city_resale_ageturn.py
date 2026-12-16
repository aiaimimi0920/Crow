"""Matched and unconditional halving controls for same-edition turns."""

from math import fsum

from .city_direction import direction
from .city_resale_agecap import protect
from .city_resale_dipcap import interval
from .city_resale_landentry import GROUPS, labels
from .city_resale_streakjoint import calls
from .city_resale_whmix import month


def deduplicate(rows):
    seen = set()
    last = {}
    first = []
    spaced = []
    for r in sorted(rows, key=lambda item: item["day"]):
        k, t = r["city"], r["origin"]
        key = k, r["ref"]
        if key not in seen:
            first.append(r)
            seen.add(key)
        if k not in last or month(last[k], 6) <= t[:7]:
            spaced.append(r)
            last[k] = t
    return {"unique": impact(first), "spaced": impact(spaced)}


def impact(rows):
    return {
        "actions": len(rows),
        "months": len({r["origin"] for r in rows}),
        "R": fsum(r["R"] for r in rows),
        "H": fsum(r["H"] for r in rows),
    }


def prepare(seq, keys, book, refs):
    previous = {}
    result = []
    for t, day, cells in seq:
        for k in keys:
            r = cells[k]["R"]
            turn = direction(previous.get(k, 0)) * direction(r) == -1
            previous[k] = r
            v = protect(r, book[t]["cities"][k])["T"]
            if not turn and r != v:
                raise ValueError("unexpected change")
            f = {"R": r, "T": v, "H": r / 2 if r != v else r, "A": r / 2 if turn else r}
            if any(direction(x) != direction(r) for x in f.values()):
                raise ValueError("lost direction")
            result.append((t, k, day, refs[t], f))
    return result


def report(data, targets, keys):
    cells = []
    actions = []
    diffs = {a: {} for a in "RH"}
    for t, k, day, ref, f in data:
        y = targets[t, k][0]
        errors = {a: abs(x - y) for a, x in f.items()}
        cells.append((f, y, errors))
        for a in "RH":
            diffs[a].setdefault(t, []).append(errors["T"] - errors[a])
        if f["T"] != f["R"]:
            actions.append(
                {
                    "city": k,
                    "origin": t,
                    "day": day,
                    "ref": ref,
                    "matched": f["T"] == f["H"],
                    "R": diffs["R"][t][-1],
                    "H": diffs["H"][t][-1],
                }
            )
    scores = {}
    for a in "RTHA":
        scores[a] = {
            "actions": sum(f[a] != f["R"] for f, _, _ in cells),
            "hits": sum(direction(f[a]) == direction(y) for f, y, _ in cells),
            "coverage": sum(bool(direction(f[a])) for f, _, _ in cells),
            "mae": fsum(e[a] for _, _, e in cells) / len(cells),
            "wrong_loss": fsum(
                e[a] for f, y, e in cells if direction(f["R"]) != direction(y)
            ),
        }
    out = {
        "scores": scores,
        "summary": impact(actions),
        "same": impact([r for r in actions if r["matched"]]),
        "different": impact([r for r in actions if not r["matched"]]),
    }
    for a, months in diffs.items():
        series = [fsum(batch) / len(keys) for batch in months.values()]
        out[a] = {
            "band": interval(series),
            "drop_city": max(
                fsum(r[a] for r in actions if r["city"] != k) for k in keys
            ),
            "drop_six": max(
                fsum(series[:i] + series[i + 6 :]) * len(keys)
                for i in range(len(series) - 5)
            ),
        }
    return out, actions


def passes(q):
    s = q["scores"]
    return (
        s["T"]["mae"] < min(s[a]["mae"] for a in "RHA")
        and s["T"]["wrong_loss"] <= s["R"]["wrong_loss"]
        and all(s["T"][name] == s["R"][name] for name in ("coverage", "hits"))
        and all(
            max(
                q[a]["drop_six"],
                q[a]["drop_city"],
                q["paired"]["unique"][a],
                q["paired"]["spaced"][a],
            )
            < 0
            for a in "RH"
        )
    )


def replay(panel, old, cal, parent, pool):
    out = {}
    for s, g in panel.items():
        tape = calls(g, old[s], s, cal)
        refs = {w["origin"]: w["reference_month"] for w in g["windows"]}
        targets = labels(g["windows"], cal)
        z = out[s] = {"checks": {"independent": False}}
        for group in GROUPS:
            keys = g["groups"][group]
            seq = tape if group == "primary" else tape[19:]
            data = prepare(seq, keys, pool[s][group]["book"], refs)
            q = z[group] = {}
            for name, part in (
                ("all", data),
                ("recent", data[-70 * len(keys) :]),
                ("late", data[-52 * len(keys) :]),
            ):
                v, rows = report(part, targets, keys)
                for a in "RT":
                    if v["scores"][a] != parent[s][group][name]["scores"][a]:
                        raise ValueError("changed scores")
                q[name] = {**v, "rows": rows}
    for group in GROUPS:
        for name in ("all", "recent", "late"):
            paired = deduplicate(
                [r for z in out.values() for r in z[group][name]["rows"]]
            )
            for z in out.values():
                z[group][name]["paired"] = paired
        for z in out.values():
            z["checks"][group] = passes(z[group]["all"]) and passes(z[group]["recent"])
    return out
