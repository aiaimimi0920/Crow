"""First monthly decline: withdrawing support vs adding a bearish intervention."""

from .city_direction import direction
from .city_resale_bearorigin import LAYERS
from .city_resale_bearpath import count, paired
from .city_resale_flatfill import history
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_volpresence import pressure
from .city_resale_whmix import month

KINDS = {(-1, -1): "P", (1, 1): "B", (1, -1): "C", (-1, 1): "D"}


def classify(before, now, counts):
    if before[-1] != 1 or now[-1] != -1 or len(counts) != 2:
        raise ValueError("not a paired first decline")
    kind = KINDS.get((before[0], now[0]), "zero")
    strong = all(n >= 3 and min(a, b) * 2 > n for n, a, b in counts)
    layer = None
    if kind in ("P", "B"):
        v = before if kind == "P" else now
        layer = next(LAYERS[j] for j in range(len(v) - 1, 0, -1) if v[j - 1] != v[-1])
    return {
        "kind": kind,
        "strong": strong,
        "actions": kind if strong and kind != "zero" else "",
        "layer": layer,
    }


def plan(tape, g, stage, cal, paths):
    pools = [set(g["groups"][j]) for j in ("joint", "market16")]
    members = set.union(*pools)
    lag = 2 if stage == "initial" else 1
    out = {}
    spans = {}
    for i, (t, day, cells) in enumerate(tape):
        old = spans
        spans = {
            k: old.get(k, 0) + 1 for k, v in cells.items() if direction(v["R"]) == 1
        }
        if i == 0:
            continue
        u, earlier, previous = tape[i - 1]
        if month(t, -1) != u[:7] or earlier >= day:
            raise ValueError("not a monthly predecessor")
        if cells.keys() != members or previous.keys() != members:
            continue
        m = history(cal, g["windows"][i], lag)[-1]
        if not earlier < str(cal[m][0]) <= day:
            raise ValueError("unavailable monthly update")
        out[t] = {}
        for k, n in old.items():
            f = cells[k]["R"]
            if direction(f) != -1:
                continue
            if direction(-f / 2) != 1:
                raise ValueError("lost coverage")
            counts = []
            for pool in pools:
                others = (pool & old.keys()) - {k}
                counts.append(
                    [
                        len(others),
                        len(others & spans.keys()),
                        sum(cal[m][1][j] > 1000 for j in others),
                    ]
                )
            before = [paths[u, k][a] for a in LAYERS[:-1]] + [
                direction(previous[k]["R"])
            ]
            now = [paths[t, k][a] for a in LAYERS[:-1]] + [direction(f)]
            out[t][k] = {
                **classify(before, now, counts),
                "before": before,
                "current": now,
                "counts": counts,
                "span": n,
                "month": str(m)[:7],
                "stage": stage,
                "forecast": f,
            }
    return out


def assess(seq, keys, targets, rows, baseline):
    out = {"ledger": rows}
    for tag, i in (("all", 0), ("recent", -70), ("late", -52)):
        batch = seq[i:]
        part = [r for r in rows if r["origin"] >= batch[0][0]]
        v = out[tag] = evaluate(batch, keys, targets, part)
        prior = baseline[tag]
        if any(v["scores"][a] != prior["scores"][a] for a in "JAR"):
            raise ValueError("different comparison")
        v["previous"] = prior["previous"]
        v["audit"] = {a: pressure(part, a, seq[-5][0]) for a in "PBCD"}
        v["unfiltered"] = {
            a: count([r for r in part if r["kind"] == a]) for a in (*"PBCD", "zero")
        }
        v["layers"] = {
            a: {
                b: count([r for r in part if r["kind"] == a and r["layer"] == b])
                for b in LAYERS[1:]
            }
            for a in "PB"
        }
    return out


def passes(q):
    p = q["all"]["audit"]["P"]
    if (
        min(
            p["drop_city"],
            p["drop_six"],
            p["adverse"],
            p["early"],
            q["paired"]["unique"][1],
            q["paired"]["spaced"][1],
        )
        <= 0
    ):
        return False
    for tag in ("all", "recent"):
        v = q[tag]
        scores = v["scores"]
        s = scores["P"]
        for base in (scores["J"], scores["R"], v["previous"]):
            if (
                s["hits"] <= base["hits"]
                or s["coverage"] < base["coverage"]
                or s["mae"] > base["mae"]
            ):
                return False
    return True


def replay(panel, old, cal, parent, paths):
    out = {}
    for stage, g in panel.items():
        tape = calls(g, old[stage], stage, cal)
        moves = plan(tape, g, stage, cal, paths[stage])
        targets = labels(g["windows"], cal)
        rows = ledger(tape, moves, targets)
        z = out[stage] = {"checks": {"independent": False}}
        for group in GROUPS:
            seq = tape if group == "primary" else tape[19:]
            keys = g["groups"][group]
            z[group] = {}
            for tag in ("long", "short"):
                part = [
                    r
                    for r in rows
                    if r["city"] in keys and (r["span"] >= 6) == (tag == "long")
                ]
                z[group][tag] = assess(
                    seq, keys, targets, part, parent[stage][group][tag]
                )
    for group in GROUPS:
        for tag in ("long", "short"):
            info = paired([r for z in out.values() for r in z[group][tag]["ledger"]])
            for z in out.values():
                z[group][tag]["paired"] = info
                if tag == "long":
                    z["checks"][group] = passes(z[group][tag])
    return out
