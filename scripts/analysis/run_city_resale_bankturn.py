"""Attribute the local credit contrast to fresh turns versus persistent calls."""

import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .run_city_regime import _verified
from .run_city_resale_turn import PARENT as REBASE

PARENT = "city-resale-localbank-20261214-v1.json"
PARENT_SHA = "29fe8670649ce1236e913dc6538b581b04362e0e05baf01be272b1b152c06e1c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKTURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a317352a17d0cea5b9554a4ec519ae6f3fd83fe57a77128e29c495eacfb0b323"
PAIRS = ("F-N", "S-N", "C-N", "X-N", "B-N", "L-N", "T-N", "F-S", "F-C", "F-B")


def consecutive(old, new):
    return str(add_months(date.fromisoformat(old + "-01"), 1))[:7] == new


def classify(previous, current):
    if not previous or not consecutive(previous["month"], current["month"]):
        return "X"
    return "F" if previous["sign"] != current["sign"] else "S"


def decide(n, old, now):
    f = dict.fromkeys("NFSCXBLT", n)
    if not now:
        return f
    kind = classify(old, now)
    if direction(n) * now["sign"] < 0:
        f[kind] = f["L"] = -n / 2
        if kind != "X":
            f["C"] = -n / 2
        if kind == "F":
            f["T"] = n / 2
        if (now["tick"] - 1000) * direction(n) < 0:
            f["B"] = -n / 2
    return f


def replay(windows, local, omit):
    evidence = {}
    for city, stats in local.items():
        for r in stats["ledger"]:
            if omit and r.get("mismatch"):
                continue
            key = (city, r["origin"])
            if key in evidence or r["public_by"] >= r["issued"]:
                raise ValueError("duplicate or late bank signal")
            evidence[key] = r
    rows = []
    previous = {}
    actions = []
    for w in windows:
        t = w["origin"]
        if rows and not consecutive(rows[-1]["origin"][:7], t[:7]):
            raise ValueError("nonconsecutive issuance")
        cells = {}
        for city, c in w["cities"].items():
            now = evidence.pop((city, t), None)
            old = previous.get(city)
            if now and now["issued"] != w["issued_on"]:
                raise ValueError("unmatched release")
            f = decide(c["forecast_pct"]["N"], old, now)
            current = project(c, f)
            cells[city] = current
            if f["L"] != f["N"]:
                actions.append(
                    {
                        "origin": t,
                        "issued": w["issued_on"],
                        "city": city,
                        "month": now["month"],
                        "type": classify(old, now),
                        "gain": int(hit(current, "L")) - int(hit(current, "N")),
                    }
                )
            previous[city] = now
        rows.append({"origin": t, "cities": cells})
    if evidence:
        raise ValueError("unmatched bank origins")
    return rows, actions


def evaluate(rows, actions, reference):
    output = {"actions": actions}
    for period, group in (("all", rows), ("recent", rows[-70:])):
        p = summarize(group, PAIRS)
        for k in "NBL":
            if p["scores"][k] != reference[period]["scores"][k]:
                raise ValueError("changed bank control")
        for field in ("gained", "lost", "net"):
            if (
                sum(p["pairs"][k + "-N"][field] for k in "FSX")
                != p["pairs"]["L-N"][field]
            ):
                raise ValueError("unaccounted credit action")
        net = p["pairs"]["F-N"]["net"]
        gains = [
            sum(hit(c, "F") - hit(c, "N") for c in w["cities"].values()) for w in group
        ]
        p["drop_year"] = net - max(
            [0] + [sum(gains[i : i + 12]) for i in range(len(gains) - 11)]
        )
        output[period] = p
    full = output["all"]
    output["passed"] = (
        all(
            output[k]["pairs"]["F-N"]["net"] > 0
            and output[k]["pairs"]["F-N"]["mae_delta_pp"] <= 0
            for k in ("all", "recent")
        )
        and full["drop_year"] > 0
        and all(full["pairs"]["F-" + k]["net"] > 0 for k in "SCB")
        and all(b["F-N"]["hit_delta_pp"][0] > 0 for b in full["intervals"].values())
    )
    return output


def first(groups):
    unique = {}
    for a in sorted(
        (a for g in groups for a in g["actions"] if a["type"] == "F"),
        key=lambda r: r["issued"],
    ):
        unique.setdefault((a["city"], a["month"]), a)
    return list(unique.values())


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in doc["files"].items():
        _verified(ROOT / f, h)
    for f, h in doc["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f == REBASE:
            proxy = json.loads(raw)["publication_proxy"]
    result = {}
    checks = {}
    for mode in ("publication_proxy", "exclude_mismatch", "article_only"):
        result[mode] = {}
        for name, stages in doc[mode].items():
            outputs = {}
            for stage, prior in stages.items():
                rows, actions = replay(
                    proxy[name][stage]["windows"],
                    prior["all"]["local"],
                    mode == "exclude_mismatch",
                )
                outputs[stage] = evaluate(rows, actions, prior)
                if mode == "publication_proxy":
                    checks[name + "_" + stage] = outputs[stage]["passed"]
            result[mode][name] = {**outputs, "first": first(outputs.values())}
    return {
        "kind": "city_resale_bankturn_v1",
        "inputs": {**doc["inputs"], PARENT: PARENT_SHA},
        "files": {
            **doc["files"],
            PROTOCOL: PROTOCOL_SHA,
            "scripts/analysis/run_city_resale_bankturn.py": sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
        },
        "retrieval": doc["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "checks": checks,
        "passed": all(checks.values()),
        **result,
    }


if __name__ == "__main__":
    run(build)
