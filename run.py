"""Run a single episode in an isolated simulator subprocess, with a local or hosted VLM."""

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from sim.lib.prefix import FirstMove as ArmMove
from skydive import launch
from skydive.client import Chat

ROOT = Path(__file__).resolve().parent


def environment(args):
    env = os.environ.copy()
    env.pop("OPENAI_API_KEY", None)
    env.update(
        BENCH_SAM=args.sam3_url,
        BENCH_MODEL=args.model or "smoke",
        CUDA_VISIBLE_DEVICES="",
        PYTHONDONTWRITEBYTECODE="1",
        PYNPUT_BACKEND="dummy",
        PYTHONHASHSEED="0",
    )
    for k, v in {
        "MUJOCO_GL": "osmesa",
        "PYOPENGL_PLATFORM": "osmesa",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "2",
        "LP_NUM_THREADS": "4",
        "MKL_NUM_THREADS": "1",
    }.items():
        env.setdefault(k, v)
    paths = [str(args.hexa.resolve())]
    env["HEXASHELL_ROOT"] = paths[0]
    if not (args.hexa / "hexashell/runtime/episode.py").is_file():
        raise SystemExit("Set HEXASHELL_ROOT to the pinned HexaShell checkout.")
    base = args.libero.resolve()
    paths.append(str(base))
    states = Path(args.states).resolve()
    if not states.is_dir():
        raise SystemExit("Convert LIBERO initial states first. See prepare.py.")
    env.update(FAST_INIT_ROOT=str(states))
    lib = base / "libero/libero"
    if not (lib / "bddl_files").is_dir():
        raise SystemExit("Set LIBERO_ROOT to the LIBERO checkout.")
    config = args.out / "libero-config"
    config.mkdir()
    paths_map = {
        "benchmark_root": lib,
        "assets": lib / "assets",
        "init_states": lib / "init_files",
        "bddl_files": lib / "bddl_files",
        "datasets": base,
    }
    (config / "config.yaml").write_text(json.dumps({k: str(p) for k, p in paths_map.items()}))
    env["LIBERO_CONFIG_PATH"] = str(config)
    if env.get("PYTHONPATH"):
        paths += [str(Path(p).resolve()) for p in env["PYTHONPATH"].split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return env


def run(args, row):
    task = row["case"] or row["task"]
    mode = args.mode
    if args.continuous and args.smoke:
        raise SystemExit("20 Hz stress mode requires a live LIBERO episode.")
    if mode == "routed" and (not args.fast_model or args.smoke):
        raise SystemExit("Routed mode requires LIBERO and a --fast-model.")
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=False)
    client = Chat(args.base_url, os.getenv("OPENAI_API_KEY"), args.out / "calls.jsonl")
    lookup_time = 0.0
    if mode == "routed":
        from skydive.route import classify

        instruction = json.loads((ROOT / "sim/lib/instructions.json").read_text())[row["task"]]
        start = time.monotonic()
        if args.cached_routes:
            with (ROOT / "results/routes.csv").open(encoding="utf-8-sig") as f:
                stored = next(r for r in csv.DictReader(f) if r["task"] == row["task"])
            route = {
                "direct": stored["decision"] == "DIRECT",
                "answer": stored["decision"],
                "cached": True,
            }
        else:
            route = classify(client, instruction, args.fast_model, "classification")
        lookup_time = time.monotonic() - start
        (args.out / "route.json").write_text(json.dumps(route))
        mode = "parallel" if route["direct"] else "baseline"
    dual = mode in ("parallel", "serial")
    if dual and not args.fast_model and not args.smoke:
        raise SystemExit("Set --fast-model for the short parallel request.")
    flags = ["--smoke"] if args.smoke else []
    if args.continuous:
        flags.append("--continuous")
    if args.strict:
        flags.append("--strict")
    if dual:
        flags.append("--glide")
    if mode == "fast":
        flags.append("--fast")
    worker = {
        "baseline": "baseline",
        "synced": "synced",
        "pure_stream": "pure_stream",
    }.get(mode, "full")
    tag = "trial"
    folder = ROOT / "sim" / "lib"
    env = environment(args)
    cmd = [
        sys.executable,
        "-Bu",
        str(folder / "episode.py"),
        task,
        row["seed"],
        tag,
        worker,
        row["arm"],
        *flags,
    ]

    def submit(obj):
        proc.stdin.write(json.dumps(obj, separators=(",", ":")) + "\n")
        proc.stdin.flush()

    def first(block):
        submit(dict(early=block))

    def point(pixel, metadata=None):
        branch = {k: metadata[k] for k in ("start_s", "end_s")} if metadata else {}
        submit(dict(point=pixel, branch=branch))
        return False

    result = None
    index = 0
    with (
        (args.out / "simulator.log").open("w") as console,
        subprocess.Popen(
            cmd,
            cwd=args.out,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=console,
            text=True,
        ) as proc,
    ):
        try:
            for line in proc.stdout:
                if line.startswith("HEXA_REQ "):
                    body = json.loads(line[9:])
                    index += 1
                    left = body["remaining_s"]
                    name = f"turn-{index}"
                    parser = ArmMove
                    callback = parser(first) if worker in ("full", "pure_stream") else None
                    try:
                        if index == 1 and dual:
                            reply = launch.lead(
                                client,
                                body,
                                left,
                                name,
                                callback,
                                point,
                                mode == "serial",
                                args.fast_model,
                            )
                        else:
                            reply = client(body, left, name, callback)
                    except TimeoutError:
                        reply = {"error": "time_limit"}
                    submit(reply)
                elif line.startswith("HEXA_DONE "):
                    result = json.loads(line[10:])
                else:
                    console.write(line)
        finally:
            proc.stdin.close()
        if proc.wait() or result is None:
            raise RuntimeError(f"Incomplete episode. See {console.name}")
    if not args.smoke:
        check = subprocess.run(
            [sys.executable, "-Bu", str(folder / "replay.py"), tag],
            env=env,
            cwd=args.out,
            text=True,
            capture_output=True,
        )
        (args.out / "replay.log").write_text(check.stdout + check.stderr)
        check.check_returncode()
        audit = json.loads(
            next(line[6:] for line in check.stdout.splitlines() if line.startswith("AUDIT "))
        )
        if not audit["replay_confirmed"]:
            raise RuntimeError("Replay failed. Inspect replay.log")
        (args.out / "audit.json").write_text(json.dumps(audit, indent=2))
    aligned = (
        all(row[k] == result.get(k) for k in ("task_hash", "init_hash", "settled_hash"))
    )
    result.update(
        id=row["id"],
        variant=mode,
        continuous=args.continuous,
        lookup_s=lookup_time,
        total_with_lookup_s=result["elapsed_s"] + lookup_time,
        aligned=aligned,
        fast_model=args.fast_model,
    )
    (args.out / "summary.json").write_text(json.dumps(result, indent=2))
    print(
        json.dumps(
            {
                key: result.get(key)
                for key in (
                    "id",
                    "variant",
                    "smoke",
                    "aligned",
                    "success",
                    "first_action_s",
                    "elapsed_s",
                    "step",
                    "turns",
                    "end",
                )
            },
            indent=2,
        )
    )
    print("Output", args.out)
    if args.strict and not aligned:
        raise RuntimeError("Different starting state from the reference run.")


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case", default="libero_object_t6@10-O")
    p.add_argument("--model", default=os.getenv("MODEL"))
    p.add_argument(
        "--sam3-url",
        default="",
        help="Optional SAM3 service for LIBERO, disabled in the main experiments",
    )
    p.add_argument("--fast-model", default=os.getenv("FAST_MODEL"))
    p.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", "http://127.0.0.1:8000/v1"))
    p.add_argument(
        "--mode",
        choices=(
            "baseline",
            "synced",
            "pure_stream",
            "full",
            "fast",
            "parallel",
            "serial",
            "routed",
        ),
        default="full",
    )
    p.add_argument("--out", type=Path, default=ROOT / "runs" / str(time.time_ns()))
    p.add_argument(
        "--hexa", type=Path, default=os.getenv("HEXASHELL_ROOT", str(ROOT / "deps/HexaShell"))
    )
    p.add_argument(
        "--libero", type=Path, default=os.getenv("LIBERO_ROOT", str(ROOT / "deps/LIBERO"))
    )
    p.add_argument(
        "--states", type=Path, default=os.getenv("FAST_INIT_ROOT", str(ROOT / "deps/init"))
    )
    p.add_argument(
        "--cached-routes",
        action="store_true",
        help="Use the recorded language-only choices with --mode routed",
    )
    p.add_argument(
        "--continuous", action="store_true", help="20 Hz wall-clock stress test in LIBERO"
    )
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--list", action="store_true")
    args = p.parse_args()
    with (ROOT / "cases.csv").open() as f:
        cases = {r["id"]: r for r in csv.DictReader(f)}
    if args.list:
        for key in cases:
            print(key)
        return
    if not args.model and not args.smoke:
        p.error("Specify --model or set MODEL.")
    if args.case not in cases:
        with (ROOT / "results/heldout_cases.csv").open() as f:
            cases.update({r["id"]: r for r in csv.DictReader(f)})
    if args.case not in cases:
        p.error("Unknown case. See --list.")
    run(args, cases[args.case])


if __name__ == "__main__":
    main()
