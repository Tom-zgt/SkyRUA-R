"""Per-episode, evaluator-only bridge for original LIBERO and HexaShell primitives.

Open a fresh original-LIBERO server first, install this gate once, then send
every tool call through gate.call. Never put this object in a model's kernel.
"""

from switchbench import Episode


class Stale(Exception):
    """A queued primitive from the previous model reply was dropped."""


class Gate:
    def __init__(self, server, key):
        self.server = server
        self.sim = sim = server.sim
        if sim.steps or sim.success:
            raise RuntimeError("Install after open and before first action")
        self.ep = Episode(sim.env, self._tip(), key)
        if self.ep.cap != sim.horizon:
            raise ValueError("Adapter and evaluator step limits differ")
        self._step = sim.step
        self._revision = None
        sim.step = self._guarded_step
        # Preserve task metadata at the source. Only the evaluator knows both instructions.
        self._status = sim.status
        sim.status = self.status

    def _tip(self):
        return {"robot0_eef_pos": self.sim.data.site_xpos[self.sim.site_id].copy()}

    def status(self):
        # A canceled subgoal can end a trial even if the active goal was never met.
        status = self._status()
        status.update(success=self.ep.success, over=self.ep.done)
        return status

    def _native(self, a):
        self._step(a)
        if self.sim.steps != self.ep.steps + 1:
            raise RuntimeError("Native simulator and switch clock disagree")
        return self._tip()

    def _guarded_step(self, a):
        if self._revision is None:
            raise RuntimeError("An unversioned action bypassed Gate.call")
        if self.ep.done or self._revision != self.ep.rev:
            return False
        result = self.ep._advance(a, self._revision, step=self._native)
        self.sim.success = self.ep.success
        # False stops follow(), grip(), wait(), arc() inside this primitive. The
        # version check above also blocks any cleanup moves from the same call.
        return result == "ok" and not self.ep.done

    def notice(self):
        """Build only after the control loop has yielded, with current RGB-D and proprioception."""
        view = self.ep.public(changed=bool(self.ep.rev))
        view["obs"] = self.sim.observe(robot_mask=False)
        return view

    def call(self, op, args, *, revision):
        if op == "close":
            self.ep.close_attempt()
            return self.server.handle(op, args)
        if op in ("open", "reset"):
            raise ValueError("One fresh server per switch episode")
        if self._revision is not None:
            raise RuntimeError("Serialize primitive calls")
        if revision != self.ep.rev:
            self.ep.stale += 1
            raise Stale(
                "Instruction changed during the previous action. Stop this plan and replan."
            )
        if self.ep.done:
            raise Stale("Trial ended")
        self._revision = revision
        try:
            return self.server.handle(op, args)
        finally:
            self._revision = None
