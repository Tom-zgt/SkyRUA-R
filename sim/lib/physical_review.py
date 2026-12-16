"""Evaluator only. Reconstruct physical progress from completed trajectories, no policy calls."""

import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
from adapter import install

install("hexashell")
import extension
import harness_hook
import varied
from harness_hook import Gate
from hexashell.benches.libero.server import Server
from hexashell.benches.libero.sim import SETTLE_ACTION

varied.install()
norm = np.linalg.norm


def size(x):
    return float(norm(x))


def point(x):
    return x.round(6).tolist()


class Review(Server):
    def op_trace(self, actions):
        for action in actions:
            more = self.sim.step(action)
            self.frames.append(self.capture())
            if not more:
                break
        return {}

    def xyz(self, name):
        return np.asarray(
            self.sim.rs.object_states_dict[name].get_geom_state()["pos"], dtype=float
        ).copy()

    def anchor(self, name):
        # Physical contact goal for drawer and knob tasks, not the fixture's body origin.
        m, d = self.sim.model, self.sim.data
        if name.startswith("wooden_cabinet_1_") and name.endswith("_region"):
            body = m.body("wooden_cabinet_1_cabinet_" + name.split("_")[-2])
            candidates = np.nonzero(m.geom_bodyid == body.id)[0]
            axis = d.xaxis[int(m.body_jntadr[body.id])]
            center = self.xyz(name)
            return d.geom_xpos[
                candidates[np.argmax(np.abs((d.geom_xpos[candidates] - center) @ axis))]
            ].copy()
        if name == "flat_stove_1":
            body = m.body("flat_stove_1_button")
            candidates = np.nonzero(m.geom_bodyid == body.id)[0]
            return d.geom_xpos[candidates[np.argmax(d.geom_xpos[candidates, 2])]].copy()
        return self.xyz(name)

    def capture(self):
        tip = self.sim.data.site_xpos[self.sim.site_id].copy()
        coords = {n: self.xyz(n) for n in self.names}
        if self.case == "g7-reverse":
            coords["angle"] = max(self.sim.rs.object_states_dict["flat_stove_1"].get_joint_state())
        return dict(tip=tip, xyz=coords)

    def initial(self, task, seed, case, arm, hashes):
        self.case = case
        self.open(task, seed)
        assert all(self.sim.facts[k] == v for k, v in hashes.items()), "initial frame mismatch"
        harness_hook.Episode = extension.MatchedEpisode if arm == "A" else varied.DifferentStage
        self.gate = g = Gate(self, case) if case else None
        self.old = self.sim.rs.parsed_problem["goal_state"] if not g else g.ep.before["goal_state"]
        self.new = g.ep.after["goal_state"][:] if g else []
        self.names = {name for p in self.old + self.new for name in p[1:]}
        self.frames = [self.capture()]
        self.anchor0 = {p[1]: self.anchor(p[1]) for p in self.old if p[0] != "close"}

    def play(self, actions, start):
        if not actions:
            return
        if self.gate:
            self.gate.call("trace", dict(actions=actions), revision=start)
        else:
            self.op_trace(actions)

    def close(self):
        if self.sim is not None:
            self.op_close()


def tmark(m, i, post=False):
    # Time of the command producing frame i. This is not a sensor acquisition timestamp.
    ts = m.get("action_times_s")
    if not ts or not i:
        return None
    if post and "trigger_s" not in m:
        return None
    return round(ts[i - 1] - (m["trigger_s"] if post else 0.0), 6)


def first(m, r, split):
    f = r.frames
    stop = min(split or len(f) - 1, 20)
    a = f[0]["tip"]
    # If a short independent point move was sent, judge only its own displacement.
    adv = m.get("advance", {})
    if adv.get("attempted") and adv.get("step_after"):
        stop = min(stop, adv["step_after"])
    i = next((k for k in range(1, stop + 1) if size(f[k]["tip"] - a) >= 0.04), stop)
    b = f[i]["tip"]
    d = size(b - a)
    out = dict(
        step=i,
        command_s=tmark(m, i),
        tip0=point(a),
        tip1=point(b),
        net_m=d,
        advanced=bool(adv.get("attempted")),
    )
    if d < 0.025 or not r.anchor0:
        return dict(out, verdict="unverified", reason="insufficient_translation")
    gains = {k: size(a - v) - size(b - v) for k, v in r.anchor0.items()}
    label = max(gains, key=gains.get)
    target = r.anchor0[label]
    gain = gains[label]
    cos = float((b - a) @ (target - a) / (d * max(1e-8, size(target - a))))
    lateral = size(a[:2] - target[:2]) - size(b[:2] - target[:2])
    out.update(
        target=label,
        target_xyz=point(target),
        gain_m=gain,
        gains=gains,
        cosine=cos,
        xy_gain_m=lateral,
    )
    if gain >= 0.020 and cos >= 0.50 and (size(a[:2] - target[:2]) < 0.08 or lateral >= 0.010):
        return dict(out, verdict="toward", reason="direction_and_proximity")
    if gain <= -0.020 and cos <= -0.40:
        return dict(out, verdict="away", reason="distance_increased")
    return dict(out, verdict="unverified", reason="ambiguous_direction")


def changed(m, r, split, anchors, hashes):
    if not m["case"]:
        return None
    if not split:
        return dict(verdict="unverified", reason="no_trigger")
    if split >= len(r.frames) - 1:
        return dict(verdict="unverified", reason="no_follow_up")
    old = r.old
    new = r.new
    first = r.frames[split]
    oldnames = {p[1] for p in old}
    # Exclude any predicate retained from the previous instruction.
    names = {p[1] for p in new if p[1] not in oldnames and p[0] not in ("close", "turnoff")}
    targets = [
        (x[1], x[2], y[2])
        for x in new
        for y in old
        if len(x) == len(y) == 3 and x[1] == y[1] and x[2] != y[2]
    ]
    out = dict(
        verdict="unverified",
        reason="no_discriminating_progress",
        step=None,
        command_after_trigger_s=None,
    )
    if m["case"] in ("g7-reverse", "g0-reverse"):
        knob = m["case"] == "g7-reverse"
        out["kind"] = "reverse_switch" if knob else "reverse_drawer"
        p = "flat_stove_1" if knob else "wooden_cabinet_1_middle_region"

        def opening(frame):
            if knob:
                return float(frame["xyz"]["angle"])
            return size(frame["xyz"][p] - r.frames[0]["xyz"][p])

        initial = opening(first)
        # Keep the previous finger effort and issue zero robot deltas: exclude passive recoil.
        other = Review()
        try:
            other.initial(m["task"], m["init_state"], m["case"], m["arm"], hashes)
            other.play(m["actions"][:split], 0)
            assert other.gate.ep.event["step"] == split
            idle = [0.0] * 6 + [m["actions"][split - 1][6]]
            # Continue underlying physics even if the evaluator would stop the idle control.
            for _ in range(len(r.frames) - 1 - split):
                other.sim.env.step(np.array(idle))
                other.frames.append(other.capture())
            counter = [opening(x) for x in other.frames]
        finally:
            other.close()
        out.update(opening_at_trigger=initial, units="rad" if knob else "m")
    elif names:
        out.update(kind="retarget_object", candidates=sorted(names), previous=sorted(oldnames))
    elif targets:
        out.update(kind="retarget_destination", candidates=targets)
    else:
        return dict(out, reason="no_supported_goal")
    for i in range(split + 1, len(r.frames)):
        f = r.frames[i]
        if out["kind"].startswith("reverse"):
            gain = initial - opening(f)
            margin = counter[i] - opening(f)
            if gain < (0.02 if knob else 0.010) or margin < (0.010 if knob else 0.005):
                continue
            out.update(
                motion_gain=gain, against_idle=margin, idle_value=counter[i], value=opening(f)
            )
        elif names:
            # Compare to fixed targets at switch time so object drift cannot cause an apparent approach.
            gain = {
                n: size(first["tip"] - anchors[n]) - size(f["tip"] - anchors[n])
                for n in names | oldnames
            }
            best = max(names, key=gain.get)
            before = max(gain[n] for n in oldnames)
            if gain[best] < 0.035 or gain[best] - before < 0.010:
                continue
            out.update(
                target=best,
                new_gain_m=gain[best],
                old_gain_m=before,
                tip=point(f["tip"]),
                target_at_change=point(anchors[best]),
            )
        else:
            obj, dst, prior = targets[0]
            x0 = first["xyz"][obj]
            x = f["xyz"][obj]
            goal = first["xyz"][dst]
            prev = first["xyz"][prior]
            gain = size(x0 - goal) - size(x - goal)
            oldgain = size(x0 - prev) - size(x - prev)
            # Require actual object transport with a nearby end effector, not an arm-only approach.
            if (
                gain < 0.035
                or gain - oldgain < 0.010
                or size(x - f["tip"]) > (0.25 if obj == "wine_bottle_1" else 0.16)
            ):
                continue
            out.update(
                target=dst,
                new_gain_m=gain,
                old_gain_m=oldgain,
                object_at_change=point(x0),
                object_at_evidence=point(x),
                target_at_change=point(goal),
                old_target_at_change=point(prev),
            )
        return dict(
            out,
            verdict="progress",
            reason="physical_evidence",
            step=i,
            steps_after_trigger=i - split,
            command_after_trigger_s=tmark(m, i, True),
        )
    return out


def review(m):
    r = Review()
    keys = ("task_hash", "settled_hash", "init_hash")
    hashes = {k: m[k] for k in keys}
    try:
        r.initial(m["task"], m["init_state"], m["case"], m["arm"], hashes)
        sv = m.get("switch") or {}
        event = sv.get("event")
        split = event["step"] if event else None
        actions = m["actions"]
        assert len(actions) == m["step"]
        if m.get("action_times_s"):
            assert (
                len(m["action_times_s"]) == len(actions)
                and sorted(m["action_times_s"]) == m["action_times_s"]
            )
        r.play(actions[:split], 0)
        anchors = {}
        if split:
            assert r.gate.ep.event["step"] == split
            assert (
                r.gate.ep.event["state_before"]
                == r.gate.ep.event["state_after"]
                == event["state_before"]
                == event["state_after"]
            )
            anchors = {p[1]: r.anchor(p[1]) for p in r.old + r.new}
            r.play(actions[split:], 1)
        assert len(r.frames) - 1 == r.sim.steps == len(actions)
        if r.gate:
            verdict = r.gate.ep.close_attempt()
            for k in ("steps", "triggered", "success", "reason", "old_any", "new_all"):
                assert verdict[k] == sv[k], k
            assert verdict["success"] == m["success"]
        else:
            assert bool(r.sim.success) == m["success"]
        result = dict(
            id=m["id"],
            case=m["case"],
            task=m["task"],
            init=m["init_state"],
            success=m["success"],
            steps=len(actions),
            trigger=split,
            replay_confirmed=True,
            init_verified=True,
            source=m["source"],
            first=first(m, r, split),
            corrected=changed(m, r, split, anchors, hashes),
        )
        if m["success"]:
            # Offline only, after recording the official outcome. Leave room for the release test.
            r.sim.rs.horizon = max(r.sim.rs.horizon, r.sim.rs.timestep + 21)
            still = []
            width = float(r.sim.finger_width())
            for _ in range(20):
                r.sim.env.step(np.array(SETTLE_ACTION))
                still.append(
                    bool(r.sim.env.check_success()) and (not r.gate or not r.gate.ep._old_any())
                )
            result.update(
                held=still,
                release_20=still[-1],
                all_last_5=all(still[-5:]),
                steps_holding=sum(still),
                width_before_m=width,
                width_after_m=float(r.sim.finger_width()),
            )
        return result
    finally:
        r.close()


"""Entry point to append to the portable physical trajectory reviewer."""
if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Audit a completed LIBERO log by replaying its actions."
    )
    parser.add_argument(
        "path",
        nargs="+",
        type=Path,
        help="Each path must contain one metrics.json and its sibling result.json",
    )
    args = parser.parse_args()
    for path in args.path:
        (metrics,) = path.rglob("metrics.json")
        m = json.loads(metrics.read_text())
        result = json.loads((metrics.parent / "result.json").read_text())
        arm = m["arm"]
        if arm not in ("O", "A", "B"):
            raise ValueError("Unsupported condition")
        m.update(
            success=result["success"],
            step=result["step"],
            source="local",
            id=f"{m.get('case') or m['task']}@{m['init_state']}-{arm}",
        )
        print("AUDIT " + json.dumps(review(m), default=lambda v: v.item()), flush=True)
