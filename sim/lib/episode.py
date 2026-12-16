"""CPU-only original LIBERO profile. Only the parent process needs a model API key."""

import json
import os
import select
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
from adapter import install
from kernel import EarlyCell
from tinycell import NOTICE, TinyCell

install("hexashell")
case, seed, tag, mode, arm = sys.argv[1:6]
if arm == "B":
    import varied

    varied.install()
elif arm == "A":
    import extension

    extension.install()
from harness_hook import Gate, Stale
from hexashell.benches.armserver import Refused
from hexashell.benches.libero.server import Server
from hexashell.benches.libero.session import LiberoSession
from hexashell.benches.libero.sim import LiberoSim
from hexashell.benches.session import SimRefused
from hexashell.runtime import episode as ep
from hexashell.runtime import llm
from switchbench import CASES

fusion = mode in ("full", "synced")
streaming = mode in ("full", "pure_stream")
task = case if arm == "O" else CASES[case]["suite"] + "_t" + str(CASES[case]["before"])
smoke = "--smoke" in sys.argv
continuous = "--continuous" in sys.argv
model = os.environ["BENCH_MODEL"]
sam = os.environ.get("BENCH_SAM", "")
clock = time.monotonic
actions = []
timing = {
    "actions": actions,
    "profile": "original-LIBERO 1.4.0 HexaShell no skills restricted cells",
    "sam3": bool(sam),
    "revision": "a7a4914a99232dc06747298144422e67bf8301e1",
    "smoke": smoke,
    "llm_s": [],
}

timing.update(
    tag=tag,
    model=model,
    mode=mode,
    arm=arm,
    case="" if arm == "O" else case,
    seed=int(seed),
    action_times_s=[],
    intervals=[],
    prefixes=[],
    task_name=task,
)


class ServerBridge:
    def __init__(self):
        self.server = Server()
        self.gate = None
        self.revision = 0

    def call(self, op, **args):
        try:
            if self.gate is None:
                body = self.server.handle(op, args)
                if op == "open":
                    if arm != "O":
                        self.gate = Gate(self.server, case)
                    timing["source_instruction"] = body["facts"]["instruction"]
            else:
                body = self.gate.call(op, args, revision=self.revision)
        except (Stale, Refused) as exc:
            raise SimRefused(str(exc), self.server.status()) from exc
        return {"ok": True, **body, "status": self.server.status()}

    def close(self):
        if self.server.sim is not None:
            self.server.op_close()


class SimSession(LiberoSession):
    deadline_budgets = 1

    def start_server(self, log_path):
        self.server = ServerBridge()

    def card(self, s):
        text, used = super().card(s)
        text = text.replace("LIBERO-PRO", "LIBERO")
        if continuous:
            text = text.replace(
                "the simulation stands still while you think",
                "the simulation advances at 20 Hz while you think, using up steps",
            )
        return text, used


class Options(ep.Settings):
    def api_key(self):
        return "host-only"


prompt = ep.cards.system_prompt
FUSION = """Use a concise, feedback-controlled motion program. Minimize model round trips. Start the first python cell immediately with direct depth measurements assigned to variables (e.g. x,y,z=robot.to_world('agentview',(u,v)).xyz). Compute coordinates from actual results in code. When clear, put an absolute safe approach m=robot.goto(...) above or in front of the target on an early separate line; use ample clearance. Continue that SAME cell through the task using measured values, guard critical steps using m.ok, gripper result .holding or actual state, and print concise diagnostics. Measure destinations before occlusion. Use robot.look() for recovery if uncertain. Use separate comparisons (x > lo and x < hi, never lo < x < hi) and avoid break and continue. Avoid long comments, narration and measurement-only cells when action is clear. On changed instructions use the latest view and current robot.state(), abandon the obsolete plan. Never guess unseen positions."""


def system(*args, **kw):
    return (
        prompt(*args, **kw).replace("LIBERO-PRO", "LIBERO")
        + "\n\nRuntime overrides for this evaluation: "
        + NOTICE
        + (
            ""
            if sam
            else "\nSAM3 is offline. Do not call robot.find or robot.measure. Instead locate pixels directly in RGB and query metric depth via robot.to_world(cam, (x, y)). Use robot.look for new pictures. Raw robot.image and robot.depth are unavailable.\n"
        )
    )


ep.cards.system_prompt = lambda *a, **kw: system(*a, **kw) + (FUSION if fusion else "")
ep.Kernel = EarlyCell if streaming else TinyCell

# Native 20 Hz keeps running during inference, including before first movement.
# Do not count the hold action as an agent command.
idle = False
buffer = b""


def next_tick():
    return e.t_agent + (len(actions) + 1) * 0.05


def receive():
    global idle, buffer
    while b"\n" not in buffer:
        deadline = next_tick()
        b = e.session.server
        blocked = b.gate is not None and b.revision != b.gate.ep.rev
        timeout = None if e.session.over or blocked else max(0.0, deadline - clock())
        if select.select([0], [], [], timeout)[0]:
            piece = os.read(0, 65536)
            if not piece:
                raise EOFError
            buffer += piece
        else:
            idle = True
            try:
                e.session.host.dispatch("wait", (1,), {})
            except Exception as exc:
                if type(exc).__name__ != "Stop":
                    raise
            finally:
                idle = False
    line, buffer = buffer.split(b"\n", 1)
    return json.loads(line)


class Relay(llm.Gateway):
    def ask(self, messages, tools, *, deadline, stop, tool_choice="auto"):
        b = e.session.server
        if streaming:
            e.kernel.pending = None
        fresh = False
        if b.gate is not None and b.revision != b.gate.ep.rev:
            fresh = True
            view = b.gate.notice()
            pics = [
                e._keep(e.conv.picture(rgb, f"{cam} now", kind="look"))
                for cam, rgb in view["obs"]["images"].items()
            ]
            e.conv.user(view["instruction"], pics)
            e.session.facts["instruction"] = view["instruction"]
            e.session.host.facts["instruction"] = view["instruction"]
            messages = e.conv.wire()
            b.revision = view["revision"]
            timing["update_sent_s"] = clock() - e.t_agent
            timing["new_instruction"] = view["instruction"]
            timing["trigger_s"] = b.gate.ep.event["time_ns"] * 1e-9 - e.t_agent
            timing["trigger_step"] = b.gate.ep.event["step"]
            print("UPDATE", timing["trigger_step"], view["instruction"], flush=True)
        now = clock()
        if smoke:
            if e.turns == 0:
                name = "python"
                block = "p=robot.to_world('agentview',(130,257)).xyz\nm=robot.goto((p[0],p[1],.17),pitch=90,yaw=0,grip='open')\n"
                args = {"code": block + "print(m)\nrobot.look('wrist')"}
                if streaming:
                    from advance import advance

                    advance(e.session.host, [130, 257], timing.setdefault("advance", {}))
                    evt = {}
                    timing["prefixes"].append(evt)
                    e.kernel.prime(block, evt)
            else:
                name = "finish"
                args = {"status": "failed", "summary": "smoke test"}
            return llm.Reply(
                "",
                [
                    {
                        "type": "function",
                        "id": "call_" + name,
                        "function": {"name": name, "arguments": json.dumps(args)},
                    }
                ],
                "tool_calls",
                llm.read_usage({}),
            )
        print(
            "HEXA_REQ "
            + json.dumps(
                {
                    "payload": self.body(messages, tools, tool_choice),
                    "remaining_s": deadline - now,
                    "fresh": fresh,
                },
                separators=(",", ":"),
            ),
            flush=True,
        )
        interval = dict(kind="llm", turn=e.turns + 1, start_s=now - e.t_agent, fresh=fresh)
        timing["intervals"].append(interval)
        sent = False
        while True:
            data = receive() if continuous else json.loads(input())
            if continuous and e.session.over:
                if "point" in data or "early" in data:
                    continue
                interval["end_s"] = timing.get("last_tick_s", clock() - e.t_agent)
                timing["drained_at_s"] = clock() - e.t_agent
                raise llm.GatewayError("simulator horizon reached", "stopped")
            if "point" in data:
                if (
                    e.turns
                    or sent
                    or len(actions) != timing.get("idle_steps", 0)
                    or clock() >= deadline
                    or "advance" in timing
                ):
                    continue
                from advance import advance

                evt = timing["advance"] = dict(
                    pixel=data["point"], start_s=clock() - e.t_agent, idle_before=len(actions)
                )
                try:
                    advance(e.session.host, data["point"], evt)
                except Exception as exc:
                    evt.update(issue=type(exc).__name__, why=str(exc)[:180])
                evt.update(end_s=clock() - e.t_agent, step_after=len(actions) - evt["idle_before"])
                continue
            if "early" not in data:
                break
            if sent or not streaming or clock() >= deadline:
                continue
            sent = True
            evt = dict(
                code=data["early"],
                start_s=clock() - e.t_agent,
                turn=e.turns + 1,
                step_before=len(actions),
            )
            timing["prefixes"].append(evt)
            e.kernel.prime(data["early"], evt)
            evt.update(end_s=clock() - e.t_agent, step_after=len(actions))
        elapsed = clock() - now
        interval["end_s"] = clock() - e.t_agent
        timing["llm_s"].append(elapsed)
        if clock() >= deadline or data.get("error") == "time_limit":
            raise llm.GatewayError("Wall budget reached", "time")
        if data.get("error"):
            raise llm.GatewayError(str(data["error"]), "failing")
        choice = data["choices"][0]
        msg = choice["message"]
        return llm.Reply(
            text=msg.get("content") or "",
            calls=msg.get("tool_calls") or [],
            finish_reason=choice.get("finish_reason"),
            usage=llm.read_usage(data.get("usage")),
            seconds=elapsed,
            raw_message=msg,
        )


ep.Gateway = Relay

step_orig = LiberoSim.step


def step(self, action):
    if self.over:
        return False
    if clock() >= e.deadline:
        raise TimeoutError("wall clock limit")
    if continuous:
        time.sleep(max(0.0, next_tick() - clock()))
    if not idle:
        timing.setdefault("first_action_s", clock() - e.t_agent)
        if "update_sent_s" in timing:
            timing.setdefault("first_corrected_dispatch_s", clock() - e.t_agent)
    else:
        timing["idle_steps"] = timing.get("idle_steps", 0) + 1
    if continuous:
        timing["last_tick_s"] = clock() - e.t_agent
        timing.setdefault("hold_flags", []).append(int(idle))
    timing["action_times_s"].append(clock() - e.t_agent)
    result = step_orig(self, action)
    actions.append([float(a) for a in action])
    if self.success:
        timing.setdefault("first_success_s", clock() - e.t_agent)
    return result


LiberoSim.step = step


class Trial(ep.Episode):
    def _answer(self, call):
        b = self.session.server
        if b.gate is not None and b.revision != b.gate.ep.rev:
            b.gate.ep.stale += 1
            if streaming and self.kernel.pending:
                self.kernel.pending = None
                self.kernel.event["cancelled"] = True
                for call0 in self.kernel.calls:
                    name = call0["name"]
                    self.robot_calls[name] = self.robot_calls.get(name, 0) + 1
            return "Instruction changed. The pending call was cancelled."
        return super()._answer(call)

    def _wrap_up(self):
        timing["elapsed_s"] = (
            timing["last_tick_s"]
            if continuous and self.session.over and actions
            else clock() - self.t_agent
        )
        if getattr(self.session.server, "gate", None) is not None:
            timing["switch"] = self.session.server.gate.ep.close_attempt()
            if not timing["switch"]["success"]:
                timing.pop("first_success_s", None)
            else:
                timing.setdefault("first_success_s", timing["elapsed_s"])
        for key in ["init_hash", "settled_hash", "task_hash", "instruction", "init_state", "task"]:
            timing[key] = getattr(self.session, "facts", {}).get(key)
        super()._wrap_up()


s = SimSession({"task_name": task, "eval_seed": int(seed)}, python=sys.executable)
e = Trial(
    s,
    Options(
        model=model,
        max_tokens=1536 if "--fast" in sys.argv else 4096,
        reasoning_effort="",
        max_turns=12,
        budget_s=180.0,
        stream=False,
        skills=False,
        sam3_url=sam,
        images_max=20,
        images_low=14,
    ),
    Path("logs") / tag,
)
e.run()
d = Path(e.rec.dir)
(d / "metrics.json").write_text(json.dumps(timing, indent=2))
record = json.loads((d / "result.json").read_text())
summary = {
    k: record[k]
    for k in [
        "success",
        "step",
        "step_limit",
        "end",
        "turns",
        "cells",
        "robot_calls",
        "errors",
        "tokens",
        "open_s",
    ]
}
summary.update({k: v for k, v in timing.items() if k not in ("actions", "action_times_s")})
print("HEXA_DONE " + json.dumps({"path": str(d), **summary}), flush=True)
