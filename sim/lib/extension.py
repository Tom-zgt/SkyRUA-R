"""Additional source-matched tasks. All changes are confined to the evaluator process."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import harness_hook
import numpy as np
import switchbench as sb

ROOT = Path(__file__).resolve().parent
EXT = {c["key"]: c for c in json.loads((ROOT / "changes.json").read_text())}
OVERRIDE = sb.resolve


def resolve(c):
    if c["key"] not in EXT:
        return OVERRIDE(c)
    from libero.libero.envs.bddl_utils import robosuite_parse_problem
    from runtime import taskfile

    p = taskfile(c["suite"], c["before"])
    before = robosuite_parse_problem(str(p))
    after = deepcopy(before)
    after["goal_state"] = deepcopy(c["goal"])
    after["language_instruction"] = c["text"].split()
    assert not set(map(tuple, after["goal_state"])) & set(map(tuple, before["goal_state"]))
    assert c["track"] in {a[1] for a in before["goal_state"]}
    return (
        before,
        after,
        dict(
            case=c,
            source_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),
            goals=[before["goal_state"], after["goal_state"]],
            instructions=[" ".join(before["language_instruction"]), c["text"]],
        ),
    )


class MatchedEpisode(sb.Episode):
    def _ready(self):
        if self.case["key"] not in EXT:
            return super()._ready()
        tip = np.asarray(self.obs["robot0_eef_pos"])
        n = self.case["track"]
        x = self.pos0[n]
        if self.case["trigger"] == "lift":
            y = self._xyz(n)
            return y[2] - x[2] >= 0.03 and np.linalg.norm(tip - y) <= 0.12
        d = np.linalg.norm(tip - x)
        threshold = 0.28 if self.case["trigger"] == "fixture" else 0.18
        return (
            np.linalg.norm(tip - self.tool0) >= 0.05
            and d <= threshold
            and np.linalg.norm(self.tool0 - x) - d >= 0.035
        )


def install():
    sb.CAPS["libero_spatial"] = 220
    sb.CASES.update(EXT)
    sb.resolve = resolve
    harness_hook.Episode = MatchedEpisode
