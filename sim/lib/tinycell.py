"""Small declarative language for robot motions. Never compiles or runs supplied code."""

import ast
import math
import operator as op
import time
from types import SimpleNamespace

NOTICE = """This runner accepts restricted Python cells. Use robot.* calls, print, named assignments, tuple/list/dict literals, indexing, result fields, number arithmetic, simple if and for over short lists or range. Do not import, define functions, use comprehensions or call arbitrary methods. Numeric abs, min, max, round, int, float, len and math.sqrt/sin/cos/atan2 are available. Plain literals and simple repeated statements are preferred."""

ROBOT = set(
    "goto arc gripper home wait find measure to_world to_pixel task state look camera things".split()
)
FUNC = dict(abs=abs, min=min, max=max, round=round, int=int, float=float, len=len)
MATH = {
    k: getattr(math, k)
    for k in ("sqrt", "sin", "cos", "tan", "atan2", "radians", "degrees", "hypot")
}
ARITH = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.FloorDiv: op.floordiv,
    ast.Mod: op.mod,
}
CMP = {
    ast.Lt: op.lt,
    ast.LtE: op.le,
    ast.Gt: op.gt,
    ast.GtE: op.ge,
    ast.Eq: op.eq,
    ast.NotEq: op.ne,
    ast.Is: op.is_,
    ast.IsNot: op.is_not,
}


def valid(name):
    if not name.isidentifier() or name.startswith("_") and name != "_":
        raise ValueError("only public names are available")
    return name


def scalar(v):
    if not isinstance(v, (float, int)) or not math.isfinite(v) or abs(v) > 1e6:
        raise ValueError("use bounded finite numbers")
    return v


class TinyCell:
    def __init__(self, workspace, dispatch, **options):
        self.dispatch = dispatch
        self.vars = {}
        self.sandbox_note = "tinycell whitelist, no Python runtime for model code"
        self.starts = 0
        self.stopped = False

    def start(self):
        self.starts += 1

    def close(self):
        pass

    def run(self, code):
        self.calls = []
        self.lines = []
        self.remaining = 2500
        t = time.monotonic()
        error = None
        try:
            if len(code) > 12000:
                raise ValueError("cell too long")
            prog = ast.parse(code).body
            for i, statement in enumerate(prog):
                v = self.node(statement)
                if i == len(prog) - 1 and isinstance(statement, ast.Expr) and v is not None:
                    self.lines.append(str(v)[:4000])
        except Exception as e:
            if type(e).__name__ == "Stop":
                self.stopped = True
            else:
                error = f"{getattr(e, 'kind', type(e).__name__)}: {getattr(e, 'text', str(e))}"[
                    :1200
                ]
        return SimpleNamespace(
            output="\n".join(self.lines)[:12000],
            error=error,
            stopped=self.stopped,
            restarted=False,
            elapsed=time.monotonic() - t,
            calls=self.calls,
        )

    def assign(self, t, v):
        if isinstance(t, ast.Name):
            self.vars[valid(t.id)] = v
        elif isinstance(t, (ast.Tuple, ast.List)):
            if len(t.elts) != len(v):
                raise ValueError("unpack arity")
            for k, val in zip(t.elts, v):
                self.assign(k, val)
        else:
            raise ValueError("only assign variables")

    def node(self, n):
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError("too many expressions")
        ev = self.node
        if isinstance(n, ast.Constant):
            if isinstance(n.value, str) and len(n.value) <= 1200 or n.value is None:
                return n.value
            return scalar(n.value)
        if isinstance(n, ast.Name):
            return self.vars[valid(n.id)]
        if isinstance(n, ast.Expr):
            return ev(n.value)
        if isinstance(n, ast.Assign):
            v = ev(n.value)
            for t in n.targets:
                self.assign(t, v)
            return
        if isinstance(n, ast.If):
            for a in n.body if ev(n.test) else n.orelse:
                ev(a)
            return
        if isinstance(n, ast.IfExp):
            return ev(n.body if ev(n.test) else n.orelse)
        if isinstance(n, ast.For):
            seq = ev(n.iter)
            if not isinstance(seq, (range, tuple, list)) or len(seq) > 32 or n.orelse:
                raise ValueError("use short simple loops")
            for x in seq:
                self.assign(n.target, x)
                for a in n.body:
                    ev(a)
            return
        if isinstance(n, (ast.Tuple, ast.List)):
            if len(n.elts) > 64:
                raise ValueError("list too long")
            seq = [ev(v) for v in n.elts]
            return tuple(seq) if isinstance(n, ast.Tuple) else seq
        if isinstance(n, ast.Dict):
            return {ev(k): ev(v) for k, v in zip(n.keys, n.values)}
        if isinstance(n, ast.Subscript):
            s = n.slice
            if isinstance(s, ast.Slice):
                s = slice(*(ev(k) if k is not None else None for k in (s.lower, s.upper, s.step)))
            else:
                s = ev(s)
            return ev(n.value)[s]
        if isinstance(n, ast.Attribute):
            if isinstance(n.value, ast.Name) and n.value.id == "math" and n.attr == "pi":
                return math.pi
            if isinstance(n.value, ast.Name) and n.value.id == "robot" and n.attr == "task":
                return self.robot("task", [], {})
            obj = ev(n.value)
            if type(obj).__module__.split(".")[0] not in ("hexashell", "rua_harness"):
                raise ValueError("fields only on robot tool results")
            value = getattr(obj, valid(n.attr))
            if callable(value):
                raise ValueError("not a field")
            return value
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            if isinstance(n.op, ast.Not):
                return not v
            if isinstance(n.op, (ast.USub, ast.UAdd)):
                return -scalar(v) if isinstance(n.op, ast.USub) else scalar(v)
        if isinstance(n, ast.BinOp):
            return scalar(ARITH[type(n.op)](scalar(ev(n.left)), scalar(ev(n.right))))
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            return CMP[type(n.ops[0])](ev(n.left), ev(n.comparators[0]))
        if isinstance(n, ast.BoolOp):
            if isinstance(n.op, ast.And):
                return all(ev(k) for k in n.values)
            return any(ev(k) for k in n.values)
        if isinstance(n, ast.Call):
            f = n.func
            if not isinstance(f, (ast.Name, ast.Attribute)):
                raise ValueError("simple calls only")
            if any(k.arg is None for k in n.keywords):
                raise ValueError("keyword expansion not supported")
            args = [ev(k) for k in n.args]
            kw = {valid(k.arg): ev(k.value) for k in n.keywords}
            if isinstance(f, ast.Name):
                if f.id == "print":
                    self.lines.append(" ".join(str(x)[:2000] for x in args)[:4000])
                    return
                if f.id == "range":
                    return range(*args)
                if f.id == "round" and len(args) > 1 and abs(args[1]) > 15:
                    raise ValueError("precision out of range")
                if f.id in FUNC and not kw:
                    return FUNC[f.id](*args)
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                if f.value.id == "robot" and f.attr in ROBOT:
                    return self.robot(f.attr, args, kw)
                if f.value.id == "math" and f.attr in MATH and not kw:
                    return MATH[f.attr](*args)
        raise ValueError("unsupported expression. Use simple robot calls, assignments and print.")

    def robot(self, name, args, kw):
        if len(self.calls) >= 48:
            raise ValueError("tool request cap")
        t = time.monotonic()
        rec = {"name": name, "args": str((args, kw))[:400]}
        self.calls.append(rec)
        try:
            return self.dispatch(name, tuple(args), kw)
        except Exception as e:
            rec["error"] = str(e)[:350]
            raise
        finally:
            rec["s"] = round(time.monotonic() - t, 4)
