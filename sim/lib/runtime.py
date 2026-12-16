"""LIBERO v1 with optional CPU cameras; PyTorch-free in the simulation process."""

import runpy
import sys
import types
from pathlib import Path

import numpy as np

sys.modules.setdefault("torch", types.ModuleType("torch"))
from libero.libero import get_libero_path
from libero.libero.envs.env_wrapper import ControlEnv

ROOT = Path(__file__).resolve().parent
MAPPING = runpy.run_path(
    str(Path(get_libero_path("benchmark_root")) / "benchmark/libero_suite_task_map.py")
)["libero_task_map"]
CAPS = {"libero_object": 280, "libero_goal": 300, "libero_10": 520}


def taskfile(suite, idx):
    return Path(get_libero_path("bddl_files")) / suite / (MAPPING[suite][idx] + ".bddl")


def create(suite, idx, cameras=True):
    return ControlEnv(
        bddl_file_name=str(taskfile(suite, idx)),
        camera_heights=512,
        camera_widths=512,
        camera_depths=True,
        hard_reset=False,
        horizon=CAPS[suite] + 11,
        has_offscreen_renderer=cameras,
        use_camera_obs=cameras,
    )


def reset(env, suite, idx, init):
    np.random.seed(init)
    env.seed(init)
    env.reset()
    states = np.load(ROOT / "init" / f"{suite}_t{idx}.npy", allow_pickle=False)
    assert 0 <= init < len(states)
    env.set_init_state(states[init])
    for i in range(10):
        obs, _, _, _ = env.step([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -1.0])
    return obs
