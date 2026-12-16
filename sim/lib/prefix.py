"""Parse an independently complete first approach in a stream of tool argument deltas."""

import ast
import json
import re


def check(block):
    """Require an unconditional final goto preceded only by measurements and arithmetic."""
    if not block.endswith("\n") or len(block) > 5000:
        return False
    try:
        tree = ast.parse(block)
    except (SyntaxError, ValueError, RecursionError):
        return False
    moves = []
    for stmt in tree.body:
        if not isinstance(stmt, (ast.Assign, ast.Expr, ast.For)):
            return False
        for x in ast.walk(stmt):
            if isinstance(x, ast.Call):
                f = x.func
                if isinstance(f, ast.Name):
                    if f.id not in (
                        "print",
                        "range",
                        "abs",
                        "min",
                        "max",
                        "round",
                        "int",
                        "float",
                        "len",
                    ):
                        return False
                elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                    if f.value.id == "math":
                        continue
                    if f.value.id != "robot":
                        return False
                    if f.attr == "goto":
                        if any(k.arg in ("by", "dry_run") for k in x.keywords):
                            return False
                        moves.append(x)
                    elif f.attr not in ("to_world", "to_pixel", "camera", "state"):
                        return False
                else:
                    return False
    if len(moves) != 1 or not isinstance(tree.body[-1], (ast.Assign, ast.Expr)):
        return False
    last = tree.body[-1].value
    if (
        isinstance(last, ast.Call)
        and isinstance(last.func, ast.Name)
        and last.func.id == "print"
        and len(last.args) == 1
    ):
        last = last.args[0]
    return last is moves[0]


class FirstMove:
    def __init__(self, send):
        self.send = send
        self.args = self.name = ""
        self.done = False
        self.scanned = 0

    def __call__(self, delta):
        if self.done:
            return
        for tc in delta.get("tool_calls") or []:
            if tc.get("index", 0) != 0:
                continue
            f = tc.get("function") or {}
            self.name += f.get("name") or ""
            self.args += f.get("arguments") or ""
            if len(self.args) > 10000:
                self.done = True
                return
            if self.name != "python" or "goto" not in self.args:
                continue
            if not re.match(r'^\s*\{\s*"code"\s*:\s*"', self.args):
                continue
            while True:
                i = self.args.find("\\n", self.scanned)
                if i < 0:
                    break
                self.scanned = i + 2
                try:
                    block = json.loads(self.args[: i + 2] + '"}')["code"]
                except ValueError:
                    continue
                if "goto" in block and check(block):
                    self.done = True
                    self.send(block)
                    return
