"""Compute paired results from the public per-episode table. No model calls."""

import argparse
import csv
import json
import random
import statistics as stats
from collections import Counter, defaultdict
from pathlib import Path


def f(row, key):
    return float(row[key]) if row[key] not in ("", None) else None


def mean(a):
    return round(stats.mean(a), 3) if a else None


def median(a):
    return round(stats.median(a), 3) if a else None


def compare(pairs, key):
    times = [(f(row, "base_" + key), f(row, "new_" + key)) for row in pairs]
    times = [(x, y) for x, y in times if x and y is not None]
    return dict(
        n=len(times),
        base_mean=mean([x for x, _ in times]),
        new_mean=mean([y for _, y in times]),
        base_median=median([x for x, _ in times]),
        new_median=median([y for _, y in times]),
        median_reduction_pct=median([100 * (1 - y / x) for x, y in times]),
        faster=sum(x > y for x, y in times),
    )


def bootstrap(rows):
    """Resample tasks within each benchmark. Keep seeds and interventions together."""
    rng = random.Random(1216)
    suites = defaultdict(lambda: defaultdict(list))
    for r in rows:
        suites[r["benchmark"]][r["task"]].append(r)
    sets = [list(d.values()) for d in suites.values()]
    deltas = []
    gains = []
    for _ in range(2000):
        group = [r for pool in sets for _ in pool for r in rng.choice(pool)]
        deltas.append(100 * sum(int(r["new_ok"]) - int(r["base_ok"]) for r in group) / len(group))
        values = [
            100 * (1 - f(r, "new_s") / f(r, "base_s")) for r in group if r["outcome"] == "kept"
        ]
        if values:
            gains.append(stats.median(values))

    def bounds(a):
        a = sorted(a)
        return [round(a[int(p * (len(a) - 1))], 2) for p in (0.025, 0.975)] if a else None

    return dict(delta_pp=bounds(deltas), paired_speed_pct=bounds(gains))


def group(rows, interval=False):
    kept = [r for r in rows if r["outcome"] == "kept"]
    changed = [r for r in rows if r["arm"] != "O"]
    out = dict(
        n=len(rows),
        cases=len({r["task"] for r in rows}),
        outcomes=dict(Counter(r["outcome"] for r in rows)),
        matched_success=compare(kept, "s"),
        matched_success_hit=compare(kept, "hit_s"),
        first_dispatch=compare(rows, "first_s"),
        matched_first_dispatch=compare(kept, "first_s"),
        corrected_dispatch=compare(changed, "response_s"),
        matched_corrected_dispatch=compare([r for r in kept if r["arm"] != "O"], "response_s"),
        all_elapsed=compare(rows, "s"),
        changes=len(changed),
        advanced=sum(int(r["advance_steps"]) > 0 for r in rows),
        prefix_moved=sum(int(r["prefix_moved"]) > 0 for r in rows),
        old_goal_reached=sum(int(r["obsolete_goal"]) for r in rows),
    )
    for p in ["base", "new"]:
        ok = [r for r in rows if int(r[p + "_ok"])]

        def total(key):
            return sum(int(r[p + "_" + key] or "0") for r in rows)

        requests = total("turns" if p == "base" else "requests")
        out[p] = dict(
            success=len(ok),
            rate=round(100 * len(ok) / len(rows), 2),
            by_30s=sum(0 < (f(r, p + "_hit_s") or 1e10) <= 30 for r in ok),
            by_60s=sum(0 < (f(r, p + "_hit_s") or 1e10) <= 60 for r in ok),
            release20=total("release20"),
            last5=total("last5"),
            turns=total("turns"),
            requests=requests,
            requests_per_success=round(requests / len(ok), 3) if ok else None,
            trigger=sum(bool(r[p + "_trigger_step"]) for r in changed),
            has_response=sum(bool(r[p + "_response_s"]) for r in changed),
            prompt_tokens=total("tokens_in"),
            cached_tokens=total("cached"),
            output_tokens=total("tokens_out"),
            direction=dict(Counter(r[p + "_direction"] for r in rows if r[p + "_direction"])),
        )
    if interval:
        out["task_bootstrap_95"] = bootstrap(rows)
    return out


def summary(rows):
    if not rows or len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Expected unique paired rows")
    if any(r["aligned"] != "1" or r["replayed"] != "1" for r in rows):
        raise ValueError("Incomplete alignment or replay")
    out = {"all": group(rows, True)}
    for b in ("LIBERO",):
        select = [r for r in rows if r["benchmark"] == b]
        if not select:
            continue
        out[b] = group(select, True)
        for arm in ("O", "A", "B", "AB"):
            g = [r for r in select if r["arm"] in arm]
            if g:
                out[b + "_" + arm] = group(g)
    for val, label in [("1", "pilot_tasks"), ("0", "other_rows")]:
        rest = [r for r in rows if r["ablate"] == val]
        if rest:
            out[label] = group(rest)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "table", nargs="?", type=Path, default=Path(__file__).parent / "results/paired.csv"
    )
    p.add_argument("--json", type=Path)
    a = p.parse_args()
    with a.table.open(encoding="utf-8-sig") as stream:
        metrics = summary(list(csv.DictReader(stream)))
    print(f"{'Group':16}{'n':>4}{'baseline':>10}{'SkyRUA-R':>11}{'Both succeeded':>17}   Median elapsed reduction")
    for name, g in metrics.items():
        print(
            f"{name:16}{g['n']:4}{g['base']['success']:10}{g['new']['success']:11}{g['matched_success']['n']:17}   {g['matched_success']['median_reduction_pct']}%"
        )
    if a.json:
        a.json.write_text(json.dumps(metrics, indent=2) + "\n")
