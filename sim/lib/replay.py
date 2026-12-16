"""Replay private evaluator traces offline before applying the baseline release test."""

import json
import re
import sys
import traceback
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


class ReplayServer(Server):
    def op_trace(self, actions):
        for action in actions:
            if not self.sim.step(action):
                break
        return {}


def check(tag):
    (track,) = (Path("logs") / tag).glob("*/metrics.json")
    m = json.loads(track.read_text())
    r = json.loads((track.parent / "result.json").read_text())
    assert not m["smoke"]
    actions = m["actions"]
    stamps = m["action_times_s"]
    assert len(actions) == len(stamps) == r["step"] <= r["step_limit"]
    assert all(len(a) == 7 for a in actions)
    assert stamps == sorted(stamps)
    assert not stamps or 0 <= stamps[0] <= stamps[-1] <= m["elapsed_s"]
    srv = ReplayServer()
    try:
        srv.open(m["task"], m["init_state"])
        sim = srv.sim
        assert all(sim.facts[k] == m[k] for k in ("task_hash", "settled_hash", "init_hash"))
        g = None
        split = None
        why = r["end"]
        if m["arm"] == "O":
            srv.op_trace(actions)
            assert bool(sim.success) == r["success"]
        else:
            sv = m["switch"]
            harness_hook.Episode = (
                extension.MatchedEpisode if m["arm"] == "A" else varied.DifferentStage
            )
            g = Gate(srv, m["case"])
            event = sv.get("event")
            split = event["step"] if event else None
            if split is not None:
                g.call("trace", dict(actions=actions[:split]), revision=0)
                assert g.ep.event and g.ep.event["step"] == split
                assert (
                    g.ep.event["state_before"]
                    == g.ep.event["state_after"]
                    == event["state_before"]
                    == event["state_after"]
                )
                assert m.get("trigger_step", split) == split
                if len(actions) > split:
                    assert stamps[split - 1] <= m["trigger_s"] <= stamps[split]
                    assert abs((stamps[split] - m["trigger_s"]) - sv["first_new_dispatch_s"]) < 0.05
                    g.call("trace", dict(actions=actions[split:]), revision=1)
            elif actions:
                g.call("trace", dict(actions=actions), revision=0)
            verdict = g.ep.close_attempt()
            for key in ("steps", "triggered", "success", "reason", "old_any", "new_all"):
                assert verdict[key] == sv[key], key
            assert verdict["steps"] == len(actions) and verdict["success"] == r["success"]
            why = verdict["reason"]
        assert sim.steps == r["step"]
        out = dict(
            tag=tag,
            task=m["task"],
            init=m["init_state"],
            case=m["case"],
            success=r["success"],
            steps=sim.steps,
            trigger=split,
            replay_confirmed=True,
            end=why,
        )
        if r["success"]:
            sim.rs.horizon = max(sim.rs.horizon, sim.rs.timestep + 21)
            still = []
            width = float(sim.finger_width())
            for _ in range(20):
                sim.env.step(np.array(SETTLE_ACTION))
                still.append(bool(sim.env.check_success()) and (g is None or not g.ep._old_any()))
            out.update(
                release_20=still[-1],
                steps_holding=sum(still),
                all_last_5=all(still[-5:]),
                width_before_m=width,
                width_after_m=float(sim.finger_width()),
                held=still,
            )
        return out
    finally:
        if srv.sim is not None:
            srv.op_close()


for tag in sys.argv[1:]:
    assert re.fullmatch("[a-zA-Z0-9_-]+", tag)
    try:
        audit = check(tag)
    except Exception as err:
        traceback.print_exc()
        audit = {"tag": tag, "replay_confirmed": False, "error": type(err).__name__}
    print("AUDIT " + json.dumps(audit), flush=True)
