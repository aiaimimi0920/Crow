"""Same-release comparisons of smaller and larger housing demand, by product."""

from datetime import date, timedelta

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_gzshare import evidence
from .city_resale_landentry import GROUPS, evaluate, labels, ledger
from .city_resale_streakjoint import calls
from .city_resale_tailturn import summarize
from .city_resale_whmix_source import bounds

DISCOVERY = {"武汉": ("2020-12",), "广州": ("2026-01", "2026-02")}


def month(t, offset):
    return str(add_months(date.fromisoformat(t).replace(day=1), offset))[:7]


def wuhan(book, t, issued, delay, seen):
    cutoff = str(date.fromisoformat(issued) - timedelta(days=delay))
    m = max((k for k, r in book.items() if r["by"] < cutoff), default="")
    if not m or m not in (month(t, -1), month(t, -2)):
        return {"source": "late"}
    a = book.get(month(m + "-01", -1))
    b = book[m]
    if not a or a["by"] >= cutoff:
        return {"source": "gap", "month": m}
    if (
        any(a[k] != b[k] for k in ("edge", "scope"))
        or not a["sum_ok"]
        or not b["sum_ok"]
    ):
        return {"source": "scope", "month": m}
    if m in seen:
        return {"source": "repeat", "month": m}
    seen.add(m)
    signs = "".join(
        "+" if x > v else "-" if y < u else "0"
        for (u, v), (x, y) in zip(bounds(a["shares"]), bounds(b["shares"]), strict=True)
    )
    exact = a["units"] is not None and b["units"] is not None
    return {
        "source": "used",
        "month": m,
        "shares": signs,
        "exact": exact,
        "up": exact and b["units"] > a["units"],
        "compatible": bool(a["units_ok"] and b["units_ok"]),
    }


def guangzhou(book, t, issued, delay):
    m = month(t, -1)
    info = evidence(book, m, issued, delay, False)
    if info["source"] == "used":
        info.update(
            month=m, exact=bool(info["bp"]), up=bool(info["bp"]) and info["bp"][0] > 0
        )
    return info


def flags(shares, up):
    small = shares == "++--"
    return (
        ("P" if small and up else "")
        + ("B" if small else "")
        + ("C" if shares == "--++" else "")
        + ("D" if up else "")
    )


def decisions(tape, wh, gz, delay):
    states, moves, seen = {}, {}, set()
    for t, issued, cells in tape:
        news = states[t] = {
            "武汉": wuhan(wh, t, issued, delay, seen),
            "广州": guangzhou(gz, t, issued, delay),
        }
        for k, r in news.items():
            if r["source"] != "used" or direction(cells[k]["R"]) != -1:
                continue
            if direction(-cells[k]["R"] / 2) != 1:
                raise ValueError("lost coverage")
            moves.setdefault(t, {})[k] = {**r, "actions": flags(r["shares"], r["up"])}
    return states, moves


def apart(r):
    return all(
        not month(r["origin"], -5) <= m <= month(r["origin"], 5)
        for m in DISCOVERY[r["city"]]
    )


def audit(seq, keys, targets, rows, baseline):
    selected = [r for r in rows if r["city"] in keys]
    z = {
        "ledger": selected,
        "audit": {a: summarize(selected, a) for a in "PBCD"},
        "excluding": {
            a: summarize([r for r in selected if apart(r)], a) for a in "PBCD"
        },
        "consistent": summarize(
            [r for r in selected if r.get("compatible", False)], "P"
        ),
    }
    for tag, i in (("all", 0), ("recent", -70)):
        s = z[tag] = evaluate(
            seq[i:], keys, targets, [r for r in selected if r["origin"] >= seq[i][0]]
        )
        for a in "JAR":
            if s["scores"][a] != baseline[tag]["scores"][a]:
                raise ValueError("changed reference")
    return z


def replay(g, stage, cal, old, parent, wh, gz):
    tape = calls(g, old, stage, cal)
    targets = labels(g["windows"], cal)
    result = {"checks": {"independent": False}}
    for delay in (0, 7):
        states, moves = decisions(tape, wh, gz, delay)
        rows = ledger(tape, moves, targets)
        result[str(delay)] = {
            "states": states,
            "groups": {
                k: audit(
                    tape if k == "primary" else tape[19:],
                    g["groups"][k],
                    targets,
                    rows,
                    parent["0"][k],
                )
                for k in GROUPS
            },
        }
    for key in GROUPS:
        main = result["0"]["groups"][key]
        p = main["audit"]["P"]
        good = (
            min(
                p["adverse"],
                p["drop_year"],
                p["spaced"],
                main["excluding"]["P"]["net"],
                result["7"]["groups"][key]["audit"]["P"]["net"],
            )
            > 0
        )
        if key == "primary":
            good &= main["consistent"]["net"] > 0
        for tag in ("all", "recent"):
            s = main[tag]["scores"]
            for base in "JR":
                good &= (
                    s["P"]["hits"] > s[base]["hits"]
                    and s["P"]["coverage"] >= s[base]["coverage"]
                    and s["P"]["mae"] <= s[base]["mae"]
                )
        result["checks"][key] = good
    return result
