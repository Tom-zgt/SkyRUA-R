"""LIBERO Switch. Evaluator-side wrapper around an already reset LIBERO ControlEnv.

Only public()/submit() responses belong on the policy transport. Keep case IDs,
oracle state, results and the simulator in the evaluator process.
"""

from __future__ import annotations

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns

import numpy as np

HERE = Path(__file__).resolve().parent
CASES = {c["key"]: c for c in json.loads((HERE / "cases.json").read_text())}
CAPS = {"libero_object": 280, "libero_goal": 300, "libero_10": 520}
VISIBLE = (
    "agentview_image",
    "robot0_eye_in_hand_image",
    "agentview_depth",
    "robot0_eye_in_hand_depth",
    "robot0_eef_pos",
    "robot0_eef_quat",
    "robot0_gripper_qpos",
    "robot0_joint_pos",
)


def state_hash(env):
    return sha256(np.ascontiguousarray(env.get_sim_state()).tobytes()).hexdigest()


def resolve(case):
    """Use exactly the source layout. The destination contributes only a goal and text."""
    from libero.libero.envs.bddl_utils import robosuite_parse_problem
    from runtime import taskfile

    paths = [taskfile(case["suite"], case[k]) for k in ("before", "after")]
    before, after = [robosuite_parse_problem(str(p)) for p in paths]
    if (
        before["problem_name"] != after["problem_name"]
        or before["goal_state"] == after["goal_state"]
    ):
        raise ValueError("Change must give a distinct goal in the same LIBERO domain")
    if not all(p[0] in ("in", "on") for q in (before, after) for p in q["goal_state"]):
        raise ValueError("Only spatial placement predicates have been audited")
    if case["trigger"] == "lift" and {p[1] for p in before["goal_state"]} != {
        p[1] for p in after["goal_state"]
    }:
        raise ValueError("Lift events must retain the object")
    if set(map(tuple, before["goal_state"])) & set(map(tuple, after["goal_state"])):
        raise ValueError("Obsolete and retained subgoals must be separable")
    meta = {
        "case": case,
        "bddl_sha256": [sha256(p.read_bytes()).hexdigest() for p in paths],
        "match": {
            k: before[k] == after[k]
            for k in ("problem_name", "fixtures", "objects", "regions", "initial_state")
        },
        "goals": [q["goal_state"] for q in (before, after)],
        "instructions": [" ".join(q["language_instruction"]) for q in (before, after)],
    }
    return before, after, meta


class Episode:
    def __init__(self, env, obs, key):
        self.env = env
        self.obs = obs
        self.case = CASES[key]
        self.before, self.after, self.meta = resolve(self.case)
        self.rev = 0
        self.steps = 0
        self.done = False
        self.success = False
        self.reason = None
        self.event = None
        self.stale = 0
        self.first_new_step_s = None
        self.cap = CAPS[self.case["suite"]]
        self.raw = env.env
        if self.raw.parsed_problem != self.before:
            raise ValueError("The episode was not initialized with the specified source BDDL")
        missing = {
            name for goal in self.meta["goals"] for p in goal for name in p[1:]
        } - self.raw.object_states_dict.keys()
        if missing:
            raise ValueError(f"Target references absent objects/sites in source scene: {missing}")
        if self._old_any() or self._new():
            raise ValueError("Pre-solved initial state")
        self.initial_hash = state_hash(env)
        self.pos0 = {p[1]: self._xyz(p[1]) for p in self.before["goal_state"]}
        self.tool0 = np.asarray(obs["robot0_eef_pos"]).copy()
        self.t0 = monotonic_ns()
        self.finish_s = None

    def _xyz(self, name):
        return np.asarray(self.raw.object_states_dict[name].get_geom_state()["pos"]).copy()

    def _old_any(self):
        return any(self.raw._eval_predicate(p) for p in self.before["goal_state"])

    def _new(self):
        return all(self.raw._eval_predicate(p) for p in self.after["goal_state"])

    def _ready(self):
        tip = np.asarray(self.obs["robot0_eef_pos"])
        if self.case["trigger"] == "approach":
            if np.linalg.norm(tip - self.tool0) < 0.05:
                return False
            return any(
                np.linalg.norm(tip - x) <= 0.18
                and np.linalg.norm(self.tool0 - x) - np.linalg.norm(tip - x) >= 0.035
                for x in self.pos0.values()
            )
        if self.case["trigger"] == "lift":
            for obj, x in self.pos0.items():
                y = self._xyz(obj)
                if y[2] - x[2] >= 0.03 and np.linalg.norm(tip - y) <= 0.12:
                    return True
            return False
        raise ValueError("Unrecognized trigger")

    def _replace(self):
        # Runs strictly between two original physics steps.
        t = monotonic_ns()
        before_hash = state_hash(self.env)
        self.raw.parsed_problem["goal_state"] = deepcopy(self.after["goal_state"])
        self.rev = 1
        after_hash = state_hash(self.env)
        if before_hash != after_hash or self.env.check_success():
            raise RuntimeError("Invalid switch: physical state changed or new goal already met")
        self.event = {
            "step": self.steps,
            "time_ns": t,
            "wall_s": (t - self.t0) * 1e-9,
            "state_before": before_hash,
            "state_after": after_hash,
        }

    def public(self, *, stale=False, changed=False):
        """Only send this response. No case name, future instruction, or privileged state."""
        text = self.meta["instructions"][self.rev]
        if self.rev:
            text = (
                "Change of plan. Cancel the previous goal. Instead, "
                + text
                + ". Do not complete the previous goal."
            )
        return {
            "instruction": text,
            "revision": self.rev,
            "steps": self.steps,
            "changed": changed,
            "stale": stale,
            "done": self.done,
            "success": self.success,
            "obs": {k: np.asarray(self.obs[k]).copy() for k in VISIBLE if k in self.obs},
        }

    def _finish(self, reason):
        if not self.done:
            self.done = True
            self.reason = reason
            self.success = reason == "new_goal"
            self.finish_s = (monotonic_ns() - self.t0) * 1e-9

    def close_attempt(self):
        """Policy finish, disconnect or wall timeout. Use for every early exit."""
        self._finish("unfinished" if self.rev else "not_triggered")
        return self.result()

    def _advance(self, action, revision, *, step=None):
        if self.done:
            raise RuntimeError("Episode ended")
        if revision != self.rev:
            self.stale += 1
            return "stale"
        a = np.asarray(action, dtype=np.float64)
        if a.shape != (7,) or not np.isfinite(a).all() or (np.abs(a) > 1.000001).any():
            raise ValueError("Expected a normalized finite 7-D LIBERO action")
        if self.rev and self.first_new_step_s is None:
            self.first_new_step_s = (monotonic_ns() - self.event["time_ns"]) * 1e-9
        self.obs = self.env.step(a)[0] if step is None else step(a)
        self.steps += 1
        old = self._old_any()
        new = self._new()
        if old:
            self._finish("obsolete_goal" if self.rev else "old_before_switch")
        elif new and not self.rev:
            self._finish("premature_new_goal")
        elif new:
            if not self.env.check_success():
                raise RuntimeError("Active LIBERO verdict disagrees with target predicate")
            self._finish("new_goal")
        elif self.steps >= self.cap:
            self._finish("step_limit" if self.rev else "not_triggered")
        elif not self.rev and self._ready():
            self._replace()
            return "changed"
        return "ok"

    def submit(self, action, *, revision):
        status = self._advance(action, revision)
        return self.public(stale=status == "stale", changed=status == "changed")

    def result(self):
        """Evaluator-only terminal record. Never return this object to an active policy."""
        if not self.done:
            raise RuntimeError("Attempt still in progress")
        return {
            "case": self.case["key"],
            "initial_hash": self.initial_hash,
            "steps": self.steps,
            "success": self.success,
            "reason": self.reason,
            "triggered": bool(self.event),
            "event": self.event,
            "stale_rejected": self.stale,
            "first_new_dispatch_s": self.first_new_step_s,
            "wall_s_from_ready": self.finish_s,
            "native_active_goal": bool(self.env.check_success()),
            "old_any": self._old_any(),
            "new_all": self._new(),
        }
