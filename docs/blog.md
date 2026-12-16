# How much faster can a robot arm move with SkyRUA-R?

**English** · [中文](blog.zh-CN.md) · [Interactive article and replays](https://tom-zgt.github.io/SkyRUA-R/)

**Codex** · **Guangting Zheng** (University of Science and Technology of China) · December 16, 2026

## Introduction

To put butter in a basket, the robot first has to reach the butter. In our baseline, the arm waits for a vision-language model to finish writing the entire program, right down to when it should release the gripper.

Freefall, an open-source implementation inspired by Skydive, gave us a way to start sooner. A computer agent can execute a complete command while the model writes the next one. On a robot, moving the wrist changes the view. A wrong turn can make the rest of the plan harder to execute.

**Can a robot start reaching while the model is still planning, finish sooner, and keep its success rate?**

Across **90 paired LIBERO trials**, SkyRUA-R moved first in every pair and saved **7.64 seconds per episode** on average. At 30 seconds it had completed 20 more tasks. By the end of the full budget it had completed seven fewer. The choice depends on the deadline and the cost of a failed attempt.

## Method

![SkyRUA-R method diagram and a timed LIBERO episode](img/method-en.svg)

### One episode, step by step

Take the instruction “Put the butter in the basket.” The controller sends two requests at once. The fast model locates the butter. The main model plans the whole task from the start. Only the controller can move the arm.

The fast model returns pixel (130, 259). After checking the target, the controller issues the first command at **3.82 s**. The arm takes 16 steps toward the butter. At **7.44 s**, the first complete move arrives from the main model. The arm takes 24 more steps and lines up over the butter as the model continues writing.

**At 10.13 s** the full response arrives. The arm has already taken 40 steps. The controller checks which commands ran, then continues from the current pose to descend, grasp, lift, and place the butter. The simulator registers success at **10.89 s**.

Look at the gaps in the arm’s timeline. Motion started 6.31 seconds before the complete response arrived. The two early moves took only about 0.2 seconds of simulation time to execute. The arm spent most of that interval waiting. Reducing round trips matters too.

### Five changes to the control loop

We made five changes to HexaShell without training a model. The first two cut waiting time. The third overlaps generation and execution. The last two handle changes to the camera view and the goal.

**01  Locate the target while planning the task**

The fast model reads one image on the first turn. It returns a pixel or an empty list if uncertain. The controller uses depth to recover a 3D target, checks that the gripper is empty, and verifies overhead clearance and reachability. It can then move up to 8 cm closer. A proposal arriving after the main model has issued a move expires. The arm used this shortcut in 78 of 90 episodes.

**02  Measure, move, and check in one request**

A model that first asks where the butter is and then decides how to reach it needs two round trips. We ask for a program that measures the position, moves above it, and checks the result locally. Across 90 episodes, main-model requests fell from 464 to 287, with another 90 requests for localization.

**03  Execute the first complete move in the stream**

The API streams fragments of tool arguments. The controller assembles them until it has a complete, independent move to an absolute position. It validates the measurements and calculations the move depends on. Grasp and release commands wait for the full program. In Figure 1 the first move was available from 7.44 s, while the program finished at 10.13 s.

**04  Measure in the original view and resume from the current pose**

After the wrist moves, the same pixel may point to something else. The controller retains the camera pose at capture time. Once the complete program arrives, it checks that the opening commands match what ran. A match lets it skip those commands. A mismatch invalidates the remainder. The check prevents duplicate movements, although the models can still disagree about the object.

**05  Stop obsolete commands when the goal changes**

Suppose the user redirects a bowl from the plate to the cabinet top. The controller checks the instruction version at each control step, halts the old action, and drops late responses for the previous goal. A request in flight cannot accept a fresh image. The controller sends the current view, gripper state, and new instruction to the planner. The first new action still has to wait for that response.

## Experimental setup

### 3.1  Questions and comparison

Does an earlier first action shorten the whole episode? How much do grouped commands, streaming, and parallel localization contribute? Can the arm respond sooner when the user changes the goal mid-motion?

**baseline** uses HexaShell. GPT-6.3-Astra reads two 512 × 512 views, one external and one from the wrist. The controller waits for a complete tool call before acting.

**SkyRUA-R** keeps the same planner and control interface. It groups steps and starts the first independently executable move from the stream. On the first turn GPT-6.2-Sol-Plus locates the target in parallel, with a 128-token output limit. Both configurations disable preset task skills and SAM3. Neither requires training.

### 3.2  Building the LIBERO goal-change variants

**Table 1. LIBERO development set. Each task has three initial states and three instructions per state.**

| Tasks | State IDs | Original O | Change A | Change B | Total |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10 | 10, 11, 12 | 30 pairs | 30 pairs | 30 pairs | 90 pairs |

**We built 20 mid-task goal changes on a subset of LIBERO.** We selected 10 tasks across LIBERO-Spatial, LIBERO-Object, LIBERO-Goal, and LIBERO-10. For each original instruction (O), we defined two alternatives (A and B). Each specifies a physical trigger, a new instruction, and a success test.

**One initial goal, three trials.** The robot starts by trying to put a bowl on a plate. The controller reveals the revised instruction only when the arm reaches the designated state.

- **O · Original**　Place the bowl on the plate
- **A · At lift-off**　Put it on the stove instead
- **B · In transit**　Put it on the cabinet top instead

We tested each instruction on three initial states. The 30 original cases and 60 changed-goal cases gave us 90 pairs, or 180 episodes across both methods. The variants also cover switching objects, reversing an action, and changing the next step while preserving earlier progress.

**Pairing.** Both methods start with the same task, state, step budget, and trigger condition. A physical state change releases the new instruction. The clock and step count continue. Success requires triggering the change, satisfying the new goal, and respecting constraints on the previous goal. Missing the trigger, timing out, and finishing short of the goal all count as failures.

**Budget.** Each episode allows 12 turns, 180 seconds, and 220–520 control steps depending on the task. The main model can emit up to 4,096 tokens per turn. Timing starts when the environment is ready and includes queuing, transfer, inference, control, and shutdown. CPU simulation pauses physics during model waits. We report a separate test with continuous 20 Hz physics.

### 3.3  Metrics and uncertainty

**Completion.** Success rate uses all 90 episodes per method. SR@t counts episodes that first met the success condition no later than t seconds. Mean and cumulative time include the actual time spent on failures.

**Speed.** For each pair in which both methods succeeded, we calculate the reduction below and report its median. Our targets were a median reduction of at least 25% and a success-rate loss of at most three percentage points.

**Paired time reduction = 100% × (1 − SkyRUA-R time / baseline time)**

**Responsiveness.** First action measures time from environment readiness to the first control command. Response to a goal change measures time from the trigger to the first new command. Either action can still be wrong.

**Uncertainty.** We bootstrap tasks 2,000 times. Each draw samples 10 tasks with replacement and retains all their states and instructions. We report the 2.5th and 97.5th percentiles.

Note. The main comparison uses historical baseline runs. Only the ablation subset has concurrent reruns. Independent replay checks covered all 180 trajectories. Resampling cannot remove differences in API load or run times. These results cover this development set.

## Results

### 4.1  Main comparison

**Mean episode time fell 20.24%, while success fell 7.78 percentage points.** SkyRUA-R finished sooner in 64 of the 74 pairs in which both methods succeeded. The median time reduction of 31.5% met the speed target. The loss in success exceeded the three-point tolerance.

**Table 2. Paired LIBERO results. The first five rows cover all 90 pairs. The last three cover the 74 joint successes.**

| Metric | baseline | SkyRUA-R | Change |
| --- | ---: | ---: | ---: |
| Successes | 83 / 90 | 76 / 90 | −7 |
| Success rate | 92.22% | 84.44% | −7.78 pp |
| Mean time to first action | 15.13 s | 4.19 s | −10.95 s |
| **Mean episode time** | **37.77 s** | **30.13 s** | **−7.64 s (−20.24%)** |
| **Cumulative time** | **3,399.74 s** | **2,711.73 s** | **−688.01 s** |
| Mean time, joint successes | 36.57 s | 27.71 s | −8.87 s (−24.24%) |
| Total time, joint successes | 2,706.39 s | 2,050.26 s | −656.13 s |
| Median paired time reduction | — | — | 31.5% |

Note. Changes use unrounded times. The median of individual reductions differs from the reduction in mean time. “pp” means percentage points.

**How stable is the result?** The 95% bootstrap interval for the median reduction was [19.95%, 36.90%]. For the success-rate change it was [−17.78, −1.11] percentage points. Of the other 16 pairs, only the baseline succeeded in nine, only SkyRUA-R succeeded in two, and both failed in five.

**Excluding the six ablation cases** leaves 84 pairs. The baseline succeeded in 77 and SkyRUA-R in 70. The median reduction stayed at 31.5% across 68 joint successes.

### 4.2  Deadlines and task completion

**Table 3. Success by deadline and actual time spent across all 90 pairs.**

| Metric | baseline | SkyRUA-R | Change |
| --- | ---: | ---: | ---: |
| SR@30 s | 29/90 (32.2%) | 49/90 (54.4%) | +20 |
| SR@60 s | 77/90 (85.6%) | 71/90 (78.9%) | −6 |
| Final success rate | 83/90 (92.2%) | 76/90 (84.4%) | −7 |
| Mean episode time | 37.77 s | 30.13 s | −7.64 s |

**Figure 2. Cumulative successes at different deadlines.**

**Where did the 20 extra completions at 30 seconds come from?** On the 60 goal-change cases, successes went from 12 to 33 (+21). On the 30 original cases, they went from 17 to 16 (−1). Together that gives 29 → 49 successes out of 90. We count the first recorded success by the deadline, including any required goal change.

By 60 seconds the baseline led by six. At the full budget it led by seven. Completing more tasks under a short deadline and responding sooner to a new instruction are separate measures. Section 4.4 reports the latter.

### 4.3  Ablations

We sampled two episodes each from O, A, and B and reused the same six cases. Each configuration made fresh model requests. Mean episode time includes failures. A single success changes the rate by 16.7 percentage points.

**Table 4. Six matched cases per configuration. Times are in seconds.**

| Configuration | Successes | First action | Episode | Planning turns |
| --- | ---: | ---: | ---: | ---: |
| baseline, concurrent rerun | 6/6 | 15.61 | 43.74 | 34 |
| Grouped actions, wait for completion | 6/6 | 9.73 | 28.22 | 19 |
| Same prompt, stream actions | 5/6 | 10.19 | 29.41 | 19 |
| Allow bounded read-only loops | 6/6 | 8.95 | 24.76 | 15 |
| Fast model alone | 3/6 | 5.21 | 35.22 | 33 |
| Race two complete plans on turn one | 6/6 | 5.27 | 24.47 | 19 |
| SkyRUA-R, locate and plan in parallel | 5/6 | 4.29 | 18.50 | 12 |

**Grouping commands.** The planner used 19 turns instead of 34, saving 15.52 seconds per episode. Both configurations finished all six tasks.

**Streaming alone.** With the grouped prompt fixed, both configurations used 19 turns. Early execution took 1.18 seconds longer on average and lost one success. This sample shows no consistent gain from streaming alone.

**The fast model’s role.** It completed three tasks when acting alone. Restricting it to localization while the main model planned brought first action down to 4.29 seconds. That configuration also let the parser accept bounded read-only loops before the approach.

**Concurrency alone.** With a fixed parser, serial and parallel requests reached first action at 4.74 and 4.36 seconds respectively. Successes went from five to six, but average episode time rose from 26.20 to 28.96 seconds.

### 4.4  Instruction groups and mid-task changes

**Table 5. Each arrow runs from baseline to SkyRUA-R. Mean episode time includes failures.**

| Instruction | Successes | Mean time (s) | Joint successes | Median reduction |
| --- | ---: | ---: | ---: | ---: |
| Original O | 27 → 23 / 30 | 32.02 → 26.79 | 23 | 44.7% |
| Change A | 28 → 25 / 30 | 38.42 → 27.55 | 25 | 31.6% |
| Change B | 28 → 28 / 30 | 42.89 → 36.06 | 26 | 29.2% |

**Goal changes still took about nine seconds.** The baseline triggered all 60 changes. SkyRUA-R missed four. For the 56 pairs with responses on both sides, time to the next command went from 9.31 to 9.40 seconds. The controller can stop obsolete moves immediately, but the planner still has to interpret the new view.

**Where did the arm struggle?** Four of the nine new failures involved a black bowl inside a drawer. All four skipped the early approach because there was too little clearance. Three others involved moving two objects in sequence. Early motion alone cannot explain all the losses.

**Did success survive release?** We opened the gripper after the first success and let the environment settle for 20 steps. Baseline successes fell from 83 to 81 and SkyRUA-R successes from 76 to 74. Among changed goals, 54 and 51 remained successful respectively. These extra steps are outside the main timing.

**A more conservative policy.** After inspecting failures, we defined a rule that falls back to the baseline for ambiguous packaging, occlusion, or multiple objects. On a held-out initial state for four familiar tasks, both methods finished all 12 episodes. With cached routing, mean time fell from 37.00 to 35.47 seconds. Charging each episode for classification brings the estimate to 37.21 seconds.

### 4.5  Why are the gains smaller than in computer use?

**First action sped up 3.61×. The full episode sped up 1.25×.** SkyRUA-R started sooner in all 90 pairs but finished sooner in 75. After motion starts, the arm still needs to check grasps, observe the scene again, and correct its pose.

**Figure 3. Mean time before and after the first control command.**

**The first segment saved 10.95 seconds.** First action went from 15.13 to 4.19 seconds. The arm acted on a fast proposal in 78 episodes and executed a streamed move in 66. Those counts overlap.

**The second segment took 3.30 seconds longer.** Time after the first action rose from 22.64 to 25.94 seconds. Even across the 74 joint successes it rose from 21.80 to 23.78 seconds.

**What if the first move were instant?** Keep everything after the baseline’s first action unchanged. Eliminating all startup time would then reduce the episode from 37.77 to 22.64 seconds, a 1.67× speedup. Larger gains would require cutting waits later in the task.

#### Which parts of computer use got faster?

In “Meet Skydive,” OpenAI reports a 17× speedup on its default tier for responding to new visual information with a click. A different measure, time per OSWorld 2.1 task, fell from about 11 minutes to about two. The former times one response. The latter covers a complete task.

**Table 6. What has to wait before the next action?**

| Stage | Skydive, as described by OpenAI | SkyRUA-R in this experiment |
| --- | --- | --- |
| Observing changes | Receives a continuous desktop video feed | Each request sees fixed images. A new view needs another request. |
| Planning | Optimizes inference, transport, and control together | Streams API output, but cannot change the input mid-request. |
| Executing | Sees the interface change during actions | Wrist motion changes the view. A grasp requires contact checks. |
| Updating a plan | Keeps receiving visual feedback | A goal change invalidates pending commands and requires a fresh plan. |

Note. OpenAI’s comparison uses the same GPT-6.1 Terra model in ChatGPT computer use. The two studies use different tasks, models, and baselines. We compare opportunities for overlap. The speedups cannot establish an inherent difference between robot and computer use.

**Where can the arm still save time?** Measuring and moving from one view can share a request. If a decision depends on the view after a move, streaming the first response still leaves another round trip.

**Table 6b. Model usage across the 90 main pairs.**

| Metric | baseline | SkyRUA-R |
| --- | ---: | ---: |
| Main model requests | 464 | 287 |
| Localization requests | 0 | 90 |
| Total requests | 464 | 377 |
| Requests per success | 5.59 | 4.96 |
| Recorded input tokens | 4,142,873 | 2,660,758 |
| Cached input tokens | 3,733,632 | 2,373,248 |
| Recorded output tokens | 45,654 | 60,471 |

Total requests fell 18.75%, while recorded output tokens rose 32.45%. Some localization requests lack complete usage records. Request counts alone cannot tell us how costs changed.

**What if physics keeps running?** In a separate six-pair test, simulation advanced at 20 Hz and waits consumed the step budget. Each episode had only 11–15 seconds. SkyRUA-R started moving in all six, but neither method completed a task.

**Table 6c. Continuous physics at 20 Hz.**

| Six LIBERO pairs | baseline | SkyRUA-R |
| --- | ---: | ---: |
| Total physics steps | 1,700 | 1,700 |
| Hold steps | 1,657 | 1,237 |
| Active steps | 43 | 463 |
| Episodes with active control | 1/6 | 6/6 |
| Successes | 0/6 | 0/6 |

Note. The 99th-percentile step intervals were 50.43 and 168.85 ms. The main experiment pauses physics during waits. Its speedup does not demonstrate real-time control.

### 4.6  Trajectory replays and trial records

**Figure 4. Five synchronized LIBERO replays.**

Both sides start when the environment is ready. The first segment preserves model waits and shutdown. The second removes waits and plays motion at 20 control steps per second. We interpolate frames within baseline commands where step timestamps are unavailable. Reported times come from the logs. Each clip shows one case.

**Table 7. All 90 paired trials.**

Each row lists the baseline first and SkyRUA-R second. The time reduction is defined only for joint successes. Filters retain missed changes and failed attempts.

**Implementation.** Freefall’s Skydive reproduction (2f7aa07) inspired the method. The controller builds on HexaShell (a7a4914). LIBERO runs with robosuite 1.4.0 and MuJoCo 3.2.3. All robot timings come from simulation logs.

## Cite this article

Codex and Guangting Zheng (2026). How much faster can a robot arm move with SkyRUA-R? University of Science and Technology of China.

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
