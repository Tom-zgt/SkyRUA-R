"""Evaluator-only additions. Load after the model-interface LIBERO adapter."""

import json
from copy import deepcopy
from pathlib import Path

import extension as ext
import harness_hook
import numpy as np
import switchbench as sb
from libero.libero.envs.bddl_utils import robosuite_parse_problem
from runtime import taskfile

VAR = {c["key"]: c for c in json.loads((Path(__file__).parent / "variants.json").read_text())}
TIMING = {}
for source, trigger in [
    ("s0-stove", "approach"),
    ("g2-bowl", "lift"),
    ("l3-top", "bowl_in"),
    ("g8-1", "approach"),
]:
    if source == "g8-1":
        c = dict(
            suite="libero_goal",
            before=8,
            track="akita_black_bowl_1",
            text="put the bowl on the stove",
            goal=[["on", "akita_black_bowl_1", "flat_stove_1_cook_region"]],
        )
    else:
        c = deepcopy(ext.EXT[source])
    c.update(key=source.split("-")[0] + "-timing", trigger=trigger, pair=source)
    TIMING[c["key"]] = c
TIMING["s0-delayed"] = dict(TIMING["s0-timing"], key="s0-delayed", trigger="carry")


def resolve(c):
    if c["key"] not in VAR and c["key"] not in TIMING:
        return ext.resolve(c)
    before = robosuite_parse_problem(str(taskfile(c["suite"], c["before"])))
    after = deepcopy(before)
    after["goal_state"] = deepcopy(c["goal"])
    after["language_instruction"] = c["text"].split()
    assert c["track"] in {p[1] for p in before["goal_state"]}
    return (
        before,
        after,
        dict(
            case=c,
            goals=[before["goal_state"], after["goal_state"]],
            instructions=[" ".join(before["language_instruction"]), c["text"]],
        ),
    )


class DifferentStage(ext.MatchedEpisode):
    def __init__(self, env, obs, key):
        self.retained = None
        super().__init__(env, obs, key)
        if self.case["trigger"] == "first_lift":
            self.lift_origins = {
                p[1]: self._xyz(p[1])
                for p in self.before["initial_state"]
                if p[0] == "on" and p[1] != "basket_1"
            }

    def _old_any(self):
        c = self.case["trigger"]
        old = self.before["goal_state"]
        if c == "bowl_in":
            return any(self.raw._eval_predicate(p) for p in old if p[0] == "close")
        if c == "one_done":
            if self.retained is None:
                return all(self.raw._eval_predicate(p) for p in old)
            return any(self.raw._eval_predicate(p) for p in old if p != self.retained)
        return super()._old_any()

    def _new(self):
        # For reversals the switch must first move away from rest.
        if not self.rev and self.case["trigger"] in ("partial_drawer", "partial_switch"):
            return False
        return super()._new()

    def _ready(self):
        c = self.case["trigger"]
        n = self.case.get("track")
        if c == "one_done":
            done = [p for p in self.before["goal_state"] if self.raw._eval_predicate(p)]
            if len(done) != 1:
                return False
            self.retained = deepcopy(done[0])
            self.after["goal_state"].append(self.retained)
            return True
        if c == "bowl_in":
            return all(
                self.raw._eval_predicate(p) for p in self.before["goal_state"] if p[0] == "in"
            )
        if c == "partial_drawer":
            return np.linalg.norm(self._xyz(n) - self.pos0[n]) >= 0.050
        if c == "partial_switch":
            return max(self.raw.object_states_dict[n].get_joint_state()) >= 0.14
        tip = np.asarray(self.obs["robot0_eef_pos"])
        if c == "lift" and n == "wine_bottle_1":
            # For a tall bottle the grasp site can be well above the body origin.
            x = self._xyz(n)
            return (
                x[2] - self.pos0[n][2] >= 0.03
                and np.linalg.norm(tip[:2] - x[:2]) < 0.085
                and abs(tip[2] - x[2]) < 0.25
            )
        if c == "first_lift":
            return any(
                self._xyz(obj)[2] - x[2] >= 0.03 and np.linalg.norm(tip - self._xyz(obj)) < 0.12
                for obj, x in self.lift_origins.items()
            )
        if c == "carry":
            d = self._xyz(n) - self.pos0[n]
            return (
                d[2] >= 0.025
                and np.linalg.norm(d[:2]) >= 0.055
                and np.linalg.norm(tip - self._xyz(n)) < 0.12
            )
        return super()._ready()

    def result(self):
        answer = super().result()
        answer.update(
            trigger_type=self.case["trigger"],
            retained=self.retained,
            target=self.after["goal_state"],
        )
        return answer


def install():
    ext.install()
    sb.CASES.update(VAR)
    sb.CASES.update(TIMING)
    sb.resolve = resolve
    harness_hook.Episode = DifferentStage
