"""Sim-only speculative dispatch. Same restrictions and total budget as TinyCell."""

import ast
import time
from types import SimpleNamespace

from prefix import check
from tinycell import TinyCell


class EarlyCell(TinyCell):
    priming = False
    pending = None

    def robot(self, name, args, kw):
        if self.priming and name == "goto":
            xyz = args[0] if args else kw.get("xyz")
            if (
                kw.get("grip") not in ("open", None, 1)
                or "by" in kw
                or not isinstance(xyz, (list, tuple))
                or len(xyz) != 3
                or not (0.085 <= xyz[2] <= 0.46 and 0.15 <= xyz[0] <= 0.82 and abs(xyz[1]) <= 0.5)
            ):
                raise ValueError("wait for full motion")
            if self.dispatch("state", (), {}).holding:
                raise ValueError("wait while holding")
            if not self.dispatch("goto", tuple(args), dict(kw, dry_run=True)).ok:
                raise ValueError("unreachable")
            self.event["attempted"] = True
        return super().robot(name, args, kw)

    def prime(self, block, event):
        if self.pending or not check(block):
            return
        snapshot = self.vars.copy()
        self.event = event
        self.calls = []
        self.lines = []
        self.remaining = 2500
        self.priming = True
        self.started = time.monotonic()
        self.problem = self.last = None
        tree = ast.parse(block)
        try:
            for stmt in tree.body:
                self.last = self.node(stmt)
        except Exception as ex:
            event["issue"] = type(ex).__name__
            event["detail"] = str(ex)[:200]
            self.problem = ex
        finally:
            self.priming = False
        if event.get("attempted"):
            self.pending = (block, tree.body)
            event["calls"] = self.calls.copy()
        else:
            self.vars = snapshot

    def run(self, code):
        if not self.pending:
            return super().run(code)
        block, head = self.pending
        self.pending = None
        error = None
        try:
            if self.problem:
                raise self.problem
            if len(code) > 12000:
                raise ValueError("cell too long")
            prog = ast.parse(code).body
            if not code.startswith(block) or [ast.dump(s) for s in prog[: len(head)]] != [
                ast.dump(s) for s in head
            ]:
                raise ValueError("approach already dispatched, inconsistent continuation cancelled")
            self.event["resumed"] = True
            v = self.last
            for statement in prog[len(head) :]:
                v = self.node(statement)
            if isinstance(prog[-1], ast.Expr) and v is not None:
                self.lines.append(str(v)[:4000])
        except Exception as ex:
            if type(ex).__name__ == "Stop":
                self.stopped = True
            else:
                error = f"{getattr(ex, 'kind', type(ex).__name__)}: {getattr(ex, 'text', str(ex))}"[
                    :1200
                ]
        return SimpleNamespace(
            output="\n".join(self.lines)[:12000],
            error=error,
            stopped=self.stopped,
            restarted=False,
            elapsed=time.monotonic() - self.started,
            calls=self.calls,
        )
