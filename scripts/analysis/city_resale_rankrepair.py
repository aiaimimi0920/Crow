"""Correct only the calendar sensitivity of already selected subgroups."""

from datetime import date


def drop_six(monthly):
    totals = {}
    for t, net in monthly.items():
        d = date.fromisoformat(t)
        key = d.year * 12 + d.month
        totals[key] = totals.get(key, 0) + net
    if not totals:
        return 0
    rolling = best = 0
    for m in range(min(totals), max(totals) + 6):
        rolling += totals.get(m, 0) - totals.get(m - 6, 0)
        best = max(best, rolling)
    return sum(totals.values()) - best


def repair(results):
    changes = []
    for stage, z in results.items():
        for width, part in ((12, z["12"]), (36, z), (60, z["60"])):
            for tag, q in part["signal"].items():
                for span in ("all", "common"):
                    for arm, r in q[span].items():
                        if sum(r["monthly"].values()) != r["net"]:
                            raise ValueError("monthly score mismatch")
                        fixed = drop_six(r["monthly"])
                        if fixed != r["drop_six"]:
                            if arm != "D":
                                raise ValueError("unexpected arm affected")
                            changes.append(
                                [stage, width, tag, span, arm, r["drop_six"], fixed]
                            )
                            r["drop_six"] = fixed
    return changes
