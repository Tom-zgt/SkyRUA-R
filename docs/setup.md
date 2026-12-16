# Set up the LIBERO simulator

**English** · [中文](setup.zh-CN.md) · [Back to the project](../README.md)

Use an isolated Linux x86_64 environment with Python 3.10, Git, OSMesa, and libGL. Start at the root of this repository. The conversion step uses PyTorch restricted loading. Use only trusted official initial states.

```bash
python3.10 -m venv .venv-libero
source .venv-libero/bin/activate
python -m pip install -r requirements-libero.txt
python -m pip install 'torch>=2.6' --index-url https://download.pytorch.org/whl/cpu
mkdir -p deps
git clone https://github.com/HexaFuture/HexaShell.git deps/HexaShell
git -C deps/HexaShell checkout --detach a7a4914a99232dc06747298144422e67bf8301e1
git clone https://github.com/Lifelong-Robot-Learning/LIBERO.git deps/LIBERO
python prepare.py deps/LIBERO deps/init
python run.py --smoke --strict
```

The adapter uses robosuite 1.4.0 and MuJoCo 3.2.3 with world-frame delta control. To reuse existing installations, set `HEXASHELL_ROOT`, `LIBERO_ROOT`, and `FAST_INIT_ROOT` to the three directories above. The simulator subprocess hides GPUs. The model service runs separately.

The smoke test issues a short known movement, then calls the finish tool. It checks the execution path and does not measure task success. Simulator versions, assets, and software rendering can affect the initial state. Pass `--strict` to verify the hashes. Report runs from different setups separately.

## Connect a model service

Set `OPENAI_BASE_URL` to the API root ending in `/v1`. The client appends `/chat/completions`. Use HTTPS for remote authenticated services. Only the parent client reads `OPENAI_API_KEY`.

Both models use the same endpoint. Set `MODEL` to the planner and `FAST_MODEL` to the locator. The study used the endpoint identifiers GPT-6.3-Astra and GPT-6.2-Sol-Plus with SAM3 disabled. Use identifiers supported by your provider. A non-streaming JSON response makes the controller wait for the whole response.

```bash
python run.py --mode parallel
python run.py --mode baseline
python run.py --mode synced
python run.py --mode full
```

The baseline uses the original prompt and waits for a complete tool call. The synced mode groups actions and waits. The full mode streams grouped actions from one model. The parallel mode adds first-turn localization. Inspect `calls.jsonl` for streamed events and `summary.json` for executed actions.

## Reproduction limits

The runner, goal-change evaluators, adapter, and recorded results are included. The simulator entry point was checked in a preconfigured environment. Three LIBERO trajectories were reproduced from local HTTP replays. We have not validated a complete installation on a blank operating system. The original experiments used a separate relay. The public runner launches a local simulator subprocess.

Model revisions, queuing, caching, and sampling can change actions and timings. Logs may contain prompts, images, and model output. Review them before sharing. Keep this runner isolated from physical hardware.
