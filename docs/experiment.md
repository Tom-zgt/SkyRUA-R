# Paired LIBERO experiments

**English** · [中文](experiment.zh-CN.md) · [Back to the project](../README.md)

[Article](https://tom-zgt.github.io/SkyRUA-R/) · [Task manifest](../cases.csv) · [Trial records](../results/paired.en.csv) · [Summary](../results/summary.json)

## Protocol

**A LIBERO subset with mid-task goal changes.** We selected 10 tasks and designed two changes per task. In one example, the robot starts moving a bowl toward a plate. At lift-off we redirect it to the stove, or during transport we redirect it to the cabinet top. The [20 variants](../results/goal_changes.csv) specify when the goal changes and what the robot must do next. Three initial states per instruction give 30 original pairs and 60 changed-goal pairs.

**Where did the 20 extra completions at 30 seconds come from?** On the 60 goal-change cases, successes went from 12 to 33 (+21). On the 30 original cases, they went from 17 to 16 (−1). Together that gives 29 → 49 successes out of 90. We count the first recorded success by the deadline, including any required goal change.

For each task we selected initial states 10, 11, and 12. Each state has the original instruction O and two task-specific changes A and B. A physical condition triggers each change. Success requires reaching the trigger, fulfilling the new instruction, and respecting constraints on the original goal. Time and step budgets continue across the change.

| Method | Runner mode | Execution |
| --- | --- | --- |
| baseline | baseline | Original HexaShell prompt, wait for the entire program |
| SkyRUA-R | parallel | Locate and plan concurrently, group commands, stream the first complete move |

The logged model identifiers are GPT-6.3-Astra and GPT-6.2-Sol-Plus. Both methods use the same planner. The fast model returns a pixel in the first turn with an output limit of 128 tokens. In 78 of 90 episodes the controller moved early using that proposal. Both methods disable preset task skills and SAM3.

The main comparison reuses baseline records with complete responses. The public baseline runner receives a stream and waits for completion, as did the concurrent baseline ablation. Queuing, sampling, network delays, and cache state can affect the comparison. The CPU simulator pauses physics during model waits. Each episode allows 180 seconds, 12 turns, and a task-specific step limit. No model was trained.

## Measurement and uncertainty

- CSV prefixes `base` and `new` represent baseline and SkyRUA-R. The first action is the first issued control command. Total time includes shutdown. Deadline counts use the first success timestamp. Time after first action includes later model calls, control, and new observations.
- Every episode contributes its actual elapsed time to the mean and total. Among 74 joint successes we compute 100% × (1 − SkyRUA-R time / baseline time) per pair, then take the median.
- With seed 1216, we resample tasks 2,000 times with replacement, keeping all three states and O, A, B together. The 95% interval is [−17.78, −1.11] percentage points for the change in success rate and [19.95%, 36.90%] for the median time reduction.
- Independent replays cover 180 trajectories. Minimum success targets were 26/30 for original tasks, 55/60 for changes, and 53/60 after release on changed goals. SkyRUA-R achieved 23/30, 53/60, and 51/60 respectively. After opening the gripper and settling for 20 more steps, the baseline retained 81/90 successes and SkyRUA-R retained 74/90. These checks fall outside the main timer.
- See [physical progress checks](../results/direction.csv). An earlier first command can still move the wrong way. Replay frames within baseline commands use interpolation where individual step times are missing. The timing tables use logged measurements.

The [English trial table](../results/paired.en.csv) and [Chinese trial table](../results/paired.csv) share the same IDs and measurements. For offline recomputation run `python3 report.py results/paired.en.csv`.

## Ablations and other checks

The [ablation summary](../results/ablations.csv) and [trial records](../results/pilot.csv) use six common cases, two per instruction group. Each setting makes fresh requests. Some configurations also change which read-only operations the parser accepts.

| Table 4 configuration | Experiment ID |
| --- | --- |
| baseline | libero/v2_baseline |
| Grouped commands, wait | libero/p_synced |
| Same prompt, streaming | libero/p_full |
| Bounded read-only loops | libero/v2_full |
| Fast model alone | libero/v2_full_fast |
| Race two complete plans | libero/v2_full_race |
| Parallel localization and planning | glide/pilot_full |

We report [continuous physics](../results/continuous.csv) and [held-out initial states](../results/heldout.csv) separately. The classification rule was fixed after inspecting development failures. State 20 was held out on previously seen tasks. We distinguish cached routing from an estimate that includes classification time. Neither experiment enters the main results.

## References

[OpenAI’s Meet Skydive](https://openai.com/index/meet-skydive/) distinguishes screen-to-click latency from OSWorld 2.1 task time. We use that distinction to analyze overlap. We did not benchmark computer use. [Freefall](https://github.com/walidboulanouar/freefall) inspired the streaming approach. The runner depends on [HexaShell at a7a4914](https://github.com/HexaFuture/HexaShell/tree/a7a4914a99232dc06747298144422e67bf8301e1).
