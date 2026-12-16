# SkyRUA-R · Planning and acting in parallel

**English** · [中文](README.zh-CN.md)

**Codex** · **Guangting Zheng** (University of Science and Technology of China)

[**Read the interactive article and watch five replays**](https://tom-zgt.github.io/SkyRUA-R/) · [Setup](docs/setup.md) · [Experiment details](docs/experiment.md) · [90 paired trials](results/paired.en.csv)

Can a robot start reaching before a vision-language model finishes writing the grasp program? SkyRUA-R asks a fast model to locate the target while the main model plans the task. A single controller checks reachability, executes complete moves from the stream, and stops obsolete actions when the goal changes. No training is required.

![Two LIBERO arms start from the same state. The first segment includes the waits. The second shows the motion step by step.](docs/img/butter-en.webp)

## Constructing the evaluation set

**A LIBERO subset with mid-task goal changes.** We selected 10 tasks and designed two changes per task. In one example, the robot starts moving a bowl toward a plate. At lift-off we redirect it to the stove, or during transport we redirect it to the cabinet top. The [20 variants](results/goal_changes.csv) specify when the goal changes and what the robot must do next. Three initial states per instruction give 30 original pairs and 60 changed-goal pairs.

## Results on LIBERO

We tested 10 tasks, three initial states per task, and three instructions per state. Each of the 90 pairs starts from the same state with the same budget.

| Metric | baseline | SkyRUA-R |
| --- | ---: | ---: |
| Mean time to first action | 15.13 s | 4.19 s |
| Mean episode time, including failures | 37.77 s | 30.13 s |
| Total elapsed time | 3,399.74 s | 2,711.73 s |
| Completed by 30 s | 29/90 | 49/90 |
| Completed by 60 s | 77/90 | 71/90 |
| Final successes | 83/90 | 76/90 |

**Mean episode time fell 20.24%. Final success fell 7.78 percentage points.** Of the 74 pairs in which both methods succeeded, SkyRUA-R finished sooner in 64. The median paired reduction was 31.5%. We reused historical baseline runs, so service load may affect timing. The results cover a development subset of LIBERO.

## Run one episode

[Set up LIBERO and HexaShell](docs/setup.md) first. Use a Chat Completions endpoint with two vision-capable models. The planner must support tool calls and streaming tool arguments. Set OPENAI_API_KEY in the environment if the service requires it. Replace the example URL and model names with your own.

```bash
export OPENAI_BASE_URL="https://your-endpoint.example/v1"
export MODEL="your-planning-model"
export FAST_MODEL="your-grounding-model"
python run.py --mode parallel
```

The default task is to put the butter in the basket. The next commands run the baseline, a single streaming model, and a trial where the goal changes while the robot is carrying a bowl.

```bash
python run.py --mode baseline
python run.py --mode full
python run.py --mode parallel --case g8-carry@10-B
```

Run `python run.py --list` to see the 90 cases. Each run creates a directory under `runs/` for timings, actions, and results. Pass `--strict` to verify the initial state. Use an isolated simulator and keep raw requests and credentials private.

## Check results offline

The report and Python tests need no API, simulator, or GPU. The page tests also need Node.js.

```bash
python3 report.py
python3 -m unittest discover -s tests
node tests/check_table.cjs
```

[Method diagram](docs/img/method-en.svg) · [Article in Markdown](docs/blog.md) · [Ablations](results/ablations.csv) · [Replay details](docs/replays/en/catalog.json)

[Freefall](https://github.com/walidboulanouar/freefall) inspired the streaming approach. SkyRUA-R builds on [HexaShell](https://github.com/HexaFuture/HexaShell) and uses tasks from [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO). Obtain third-party software, simulation assets, and model access separately under their respective terms.

## Citation

For the [article citation](docs/skyruar.bib), use the BibTeX below. The [repository citation](CITATION.cff) describes the software.

```bibtex
@misc{codex2026skyruar,
  author = {{Codex} and Zheng, Guangting},
  title  = {How Much Faster Can a Robot Arm Move with {SkyRUA-R}?},
  year   = {2026},
  month  = dec,
  url    = {https://tom-zgt.github.io/SkyRUA-R/},
  note   = {Guangting Zheng is affiliated with the University of Science and Technology of China}
}
```
