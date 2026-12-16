"""Offline consistency checks for the reported simulation runs."""

import csv
import json
import unittest
from collections import Counter
from pathlib import Path

from report import summary

ROOT = Path(__file__).resolve().parents[1]


def read_csv(name):
    with (ROOT / name).open(encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


class Results(unittest.TestCase):
    def test_paired(self):
        rows = read_csv("results/paired.csv")
        self.assertCountEqual(
            [r["id"] for r in read_csv("cases.csv")], [r["id"] for r in rows]
        )
        self.assertTrue(all(r["aligned"] == r["replayed"] == "1" for r in rows))
        expected = json.loads((ROOT / "results/summary.json").read_text())
        self.assertEqual(json.loads(json.dumps(summary(rows))), expected)
        for t, target in [(30, [29, 49]), (60, [77, 71]), (180, [83, 76])]:
            hits = [
                sum(float(r[f"{method}_hit_s"] or "inf") <= t for r in rows)
                for method in ["base", "new"]
            ]
            self.assertEqual(hits, target)

    def test_balanced_ablations(self):
        cases = [r for r in read_csv("cases.csv") if r["ablate"] == "1"]
        pilot = read_csv("results/pilot.csv")
        table = read_csv("results/ablations.csv")
        self.assertCountEqual(
            {r["experiment"] for r in pilot}, [r["experiment"] for r in table]
        )
        for row in table:
            runs = [r for r in pilot if r["experiment"] == row["experiment"]]
            self.assertEqual(len(runs), int(row["n"]))
            self.assertEqual(sum(int(r["success"]) for r in runs), int(row["success"]))
            self.assertEqual(Counter(r["arm"] for r in runs), Counter("OOAABB"))
            self.assertCountEqual(
                [r["id"] for r in runs],
                [r["id"] for r in cases if r["benchmark"] == runs[0]["benchmark"]],
            )

    def test_metrics(self):
        values = summary(read_csv('results/paired.csv'))['all']
        self.assertEqual(values['n'], 90)
        self.assertEqual(values['cases'], 10)
        self.assertEqual(values['outcomes'], dict(kept=74, lost=9, gain=2, both_failed=5))
        self.assertEqual(values['matched_success']['median_reduction_pct'], 31.458)
        self.assertEqual(values['first_dispatch']['faster'], 90)
        self.assertEqual(values['corrected_dispatch']['n'], 56)
        self.assertEqual(values['task_bootstrap_95']['delta_pp'], [-17.78, -1.11])

    def test_bilingual_tables(self):
        raw = read_csv("results/paired.csv")
        english = read_csv("results/paired.en.csv")
        self.assertEqual(len(english), 90)
        for a, b in zip(raw, english):
            for key in a.keys() - {'title', 'goal'}:
                self.assertEqual(a[key], b[key])
            self.assertTrue(b['title'].isascii() and b['goal'].isascii())
        self.assertEqual(summary(english), summary(raw))
        chinese_clips = json.loads((ROOT / 'docs/replays/catalog.json').read_text())
        english_clips = json.loads((ROOT / 'docs/replays/en/catalog.json').read_text())
        self.assertEqual(len(english_clips), 5)
        for a, b in zip(chinese_clips, english_clips):
            for key in ["id", "seed", "task", "runs"]:
                self.assertEqual(a[key], b[key])

    def test_change_catalog_and_deadline(self):
        runs = read_csv("results/paired.csv")
        variants = read_csv("results/goal_changes.csv")
        cases = {r["id"]: r for r in read_csv("cases.csv")}
        self.assertEqual(len(variants), 20)
        self.assertEqual(len({r["variant"] for r in variants}), 20)
        self.assertEqual(Counter(v["task"] for v in variants), {r["task"]: 2 for r in runs})
        for v in variants:
            matched = [r for r in runs if cases[r["id"]]["case"] == v["variant"]]
            self.assertEqual({r["seed"] for r in matched}, {"10", "11", "12"})
            self.assertTrue(all(r["goal"] == v["new_goal_zh"] for r in matched))
            spec = next(row for row in json.loads((ROOT / v["spec_file"]).read_text())
                        if row["key"] == v["variant"])
            self.assertEqual(v["trigger"], spec["trigger"])
        for arms, counts in [("O", [17, 16]), ("AB", [12, 33]), ("OAB", [29, 49])]:
            actual = [sum(float(r[key+"_hit_s"] or "inf") <= 30
                          for r in runs if r["arm"] in arms) for key in ("base","new")]
            self.assertEqual(actual, counts)
