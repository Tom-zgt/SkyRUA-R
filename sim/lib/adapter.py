"""Process-local original LIBERO / robosuite 1.4 compatibility for the 3D harness."""

import hashlib
import json
import os
import socket
import sys
import types
from pathlib import Path

import numpy as np


def digest(a):
    return hashlib.sha256(np.ascontiguousarray(a, dtype="<f8").tobytes()).hexdigest()


def install(package="rua_harness"):
    from importlib import import_module

    B = package + ".benches"
    A = import_module(B + ".arm")
    S = import_module(B + ".libero.sim")
    C = import_module(B + ".libero.control")
    if getattr(S, "_original_adapter", False):
        return
    # Original LIBERO imports torch solely to load initial states. We preconvert them in
    # a separate weights_only CPU process and never call the torch-based loader.
    sys.modules.setdefault("torch", types.ModuleType("torch"))
    import robosuite

    if robosuite.__version__ != "1.4.0":
        raise RuntimeError(robosuite.__version__)
    from libero.libero import benchmark
    from libero.libero.envs import OffScreenRenderEnv

    def task_of(suite_name, index):
        suite = benchmark.get_benchmark_dict()[suite_name](task_order_index=0)
        info = suite.get_task(index)
        file = Path(os.environ["FAST_INIT_ROOT"]) / (info.init_states_file + ".npy")
        states = np.load(file, allow_pickle=False)
        return info, states, suite.get_task_bddl_file_path(index)

    def make(bddl, steps, size=512, embodiment=None, render=True):
        assert embodiment in (None, "panda") and render
        return OffScreenRenderEnv(
            has_offscreen_renderer=True,
            gripper_types="default",
            bddl_file_name=bddl,
            camera_names=list(S.P.CAMERAS.values()),
            camera_heights=size,
            camera_widths=size,
            camera_depths=False,
            use_camera_obs=False,
            horizon=steps + S.P.SETTLE_STEPS + 1,
            hard_reset=False,
        )

    def init(self, sim, log=None):
        robot = sim.rs.robots[0]
        assert sim.rs.action_dim == 7
        osc = robot.controller
        if not osc.use_delta or osc.name != "OSC_POSE":
            raise RuntimeError("expected the world-frame delta OSC")
        # 1.4 deltas are in world axes. In 1.5 they are expressed in the OSC origin axes.
        osc.input_type = "delta"
        osc.origin_ori = np.eye(3)
        A.Arm.__init__(self, sim, osc, robot.gripper, log=log)

    S.task_of = task_of
    S.make = make
    S.GRIP_SITE = "gripper0_grip_site"
    S.FINGER_JOINTS = ("gripper0_finger_joint1", "gripper0_finger_joint2")
    old = A.check_tool_axes

    def check_axes(model, data, site_id, site_to_tool, **kw):
        return old(
            model,
            data,
            site_id,
            site_to_tool,
            pads=("gripper0_finger1_pad_collision", "gripper0_finger2_pad_collision"),
            hand="gripper0_right_gripper",
        )

    A.check_tool_axes = check_axes
    C.Robot.__init__ = init
    reset = S.LiberoSim.reset

    def stamped(self, seed):
        facts = reset(self, seed)
        i = int(facts["init_state"])
        facts.update(
            init_hash=digest(self.init_states[i]),
            settled_hash=digest(self.rs.sim.get_state().flatten()),
            task_hash=hashlib.sha256(Path(self.bddl).read_bytes()).hexdigest(),
        )
        print(
            "START_STATE",
            json.dumps(
                {
                    k: facts[k]
                    for k in [
                        "task",
                        "init_state",
                        "instruction",
                        "init_hash",
                        "settled_hash",
                        "task_hash",
                    ]
                }
            ),
            flush=True,
        )
        return facts

    S.LiberoSim.reset = stamped
    S._original_adapter = True


if __name__ == "__main__":
    p = os.environ.get("HARNESS_PACKAGE", "rua_harness")
    assert sys.argv[1:3] == ["-m", p + ".benches.libero.server"]
    install(p)
    from importlib import import_module

    srv = import_module(p + ".benches.libero.server")
    arm = import_module(p + ".benches.armserver")
    with socket.socket(fileno=int(sys.argv[3])) as sock:
        arm.serve(sock, srv.Server())
