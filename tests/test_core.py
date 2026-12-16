import csv
import json
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from sim.lib.advance import advance
from sim.lib.prefix import FirstMove, check
from skydive.launch import lead
from skydive.route import classify
from skydive.stream import read_events

APPROACH = "x,y,z=robot.to_world('agentview',(100,200)).xyz\nm=robot.goto((x,y,.22))\n"


class Core(unittest.TestCase):
    def test_one_prefix_before_complete_tool(self):
        out = []
        reader = FirstMove(out.append)
        raw = json.dumps({"code": APPROACH + "robot.gripper('close')\n"})
        for i, c in enumerate(raw):
            reader(
                {
                    "tool_calls": [
                        {
                            "index": 0,
                            "function": {"name": "python" if not i else "", "arguments": c},
                        }
                    ]
                }
            )
            if i == len(raw) - 5:
                self.assertEqual(out, [APPROACH])
        self.assertEqual(out, [APPROACH])

    def test_no_partial_or_relative_commands(self):
        for b in (
            APPROACH[:-1],
            "robot.goto(by=(.1,0,0))\n",
            "robot.gripper(0)\n" + APPROACH,
            "if True:\n robot.goto((.1,.2,.3))\n",
            APPROACH + APPROACH,
            "import os\n" + APPROACH,
            'open("/tmp/result")\n' + APPROACH,
        ):
            self.assertFalse(check(b))

    def test_second_tool_ignored(self):
        out = []
        FirstMove(out.append)(
            {
                "tool_calls": [
                    {
                        "index": 1,
                        "function": {"name": "python", "arguments": json.dumps({"code": APPROACH})},
                    }
                ]
            }
        )
        self.assertFalse(out)

    def test_cached_pixels_and_bounds(self):
        class Host:
            session = SimpleNamespace(step=0)

            def views(self):
                return "frame0"

            def _look(self):
                return "fresh"

            def dispatch(self, op, args, kwargs):
                if op == "state":
                    return SimpleNamespace(at=(0.45, 0, 0.26), step=0, holding=False, gripper=1)
                if op == "to_world":
                    return SimpleNamespace(xyz=(0.42, -0.23, 0.04))
                if op == "goto":
                    if not kwargs.get("dry_run"):
                        self.session.step += 12
                    return SimpleNamespace(ok=True)
                raise AssertionError(op)

        host = Host()
        for pixel in [[512, 240], [0, 1], [45.5, 234], [True, 33], []]:
            evt = {}
            advance(host, pixel, evt)
            self.assertIn("skip", evt)
        evt = {}
        advance(host, [240, 320], evt)
        self.assertTrue(evt["ok"])
        self.assertEqual(host._views, (12, "frame0"))
        self.assertLessEqual(__import__("math").dist(evt["start"], evt["dest"]), 0.080001)
        self.assertEqual(host._look(), "fresh")
        self.assertIsNone(host._views)

    def test_fallback(self):
        for s in ["DIRECT\n", "uncertain", "INSPECT"]:
            decision = classify(
                lambda *args: {"choices": [{"message": {"content": s}}]}, "instruction", "test", "a"
            )
            self.assertEqual(decision["direct"], s.strip() == "DIRECT")

    def test_no_late_point(self):
        body = {
            "payload": {
                "messages": [
                    {
                        "content": [
                            {"type": "text", "text": "Instruction: Place cup"},
                            {
                                "type": "image_url",
                                "image_url": {"url": "data:image/jpeg;base64,AA=="},
                            },
                        ]
                    }
                ]
            }
        }

        def fake(request, left, tag, callback):
            if tag.endswith("point"):
                time.sleep(0.05)
                return {"choices": [{"message": {"content": "[12,44]"}}]}
            return {"ok": True}

        received = []
        result = lead(
            fake, body, 2, "trial", FirstMove(lambda b: None), received.append, False, "fast"
        )
        time.sleep(0.1)
        self.assertEqual(result, {"ok": True})
        self.assertFalse(received)

    def test_reassemble(self):
        def chunk(content, finish=None):
            return (
                "data: "
                + json.dumps(
                    {"choices": [{"delta": {"content": content}, "finish_reason": finish}]}
                )
            ).encode()

        t = time.monotonic()
        out = read_events(
            [chunk("a"), b": ping", chunk("b", "stop"), b"data: [DONE]"], t + 1, None, {}, t, "test"
        )
        self.assertEqual(out["choices"][0]["message"]["content"], "ab")
        with self.assertRaises(RuntimeError):
            read_events([chunk("a")], t + 1, None, {}, t, "test")

    def test_manifest(self):
        with (Path(__file__).resolve().parents[1] / "cases.csv").open() as f:
            data = list(csv.DictReader(f))
        self.assertEqual(len(data), 90)
        self.assertEqual(len({r["id"] for r in data}), 90)
        for bench in ["LIBERO"]:
            for arm in "OAB":
                g = [r for r in data if r["benchmark"] == bench and r["arm"] == arm]
                self.assertEqual(len(g), 30)
                self.assertEqual(sum(int(r["ablate"]) for r in g), 2)


if __name__ == "__main__":
    unittest.main()
