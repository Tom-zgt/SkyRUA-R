# LIBERO 配对实验与复算

[English](experiment.md) · **中文** · [返回项目](../README.zh-CN.md)

[博客](https://tom-zgt.github.io/SkyRUA-R/zh.html) · [任务清单](../cases.csv) · [逐局数据](../results/paired.csv) · [汇总](../results/summary.json)

## 主实验

每个任务选初态 10、11、12。每个初态分别跑原任务 O、改变目标的 A 和 B。两种改令由各任务的物理状态触发，并在运行期间切换目标。评测要求触发改令、完成新目标并满足对原目标的限制。计时和步数沿用整局预算。

| 方法 | 运行模式 | 执行逻辑 |
| --- | --- | --- |
| baseline | baseline | HexaShell 原始提示，等待完整动作程序 |
| SkyRUA-R | parallel | 首帧并行定位与规划，合并操作并流式执行 |

主测记录中的模型标识为 GPT-6.3-Astra 与 GPT-6.2-Sol-Plus。两组使用同一主模型。快速模型只返回首帧像素，输出上限 128 token。90 局中有 78 局由快速定位提前移动。主测关闭预置任务技能和 SAM3。

主实验 baseline 使用历史完整回复记录。公开脚本通过流式传输等待完整回复，消融里的同期 baseline 也采用这一方式。服务端排队、网络、缓存和模型采样会影响结果。仿真在 CPU 上执行，等待模型时暂停物理。每局上限 180 秒、12 轮，控制步数上限依任务而定。全程未训练模型。

## 计时和统计

- 前缀 base 和 new 在 CSV 中分别对应 baseline 和 SkyRUA-R。首动计到首次下发控制，整局计到回合结束。截止时间成功数按首次通过判据的时刻统计。首动之后还包括等待模型与重新观察。
- 含失败的平均和累计耗时使用实际时间。共同成功的 74 对逐对计算 100% × (1 − SkyRUA-R 耗时 / baseline 耗时)，再取中位数。
- 以任务为单位有放回重采样 2,000 次，保留同一任务的三个初态及 O、A、B，随机种子为 1216。成功率变化区间为 [−17.78, −1.11] 个百分点，共同成功的耗时降幅中位数区间为 [19.95%, 36.90%]。
- 180 条轨迹均经独立回放。预定的原任务、改令、改令松爪后成功下限分别为 26/30、55/60、53/60，SkyRUA-R 实测为 23/30、53/60、51/60。两种方法松爪静置 20 步后分别保持 81/90、74/90。额外检验不计入主实验时间。
- 物理进展见[逐局检查](../results/direction.csv)。首个控制发生得早，仍可能走错方向。同步视频的 baseline 缺少逐步时刻，同一指令内部按耗时插值。统计使用实测时间戳。

## 消融与单独验证

[消融汇总](../results/ablations.csv)和[逐局记录](../results/pilot.csv)各配置复用同一组 6 个回合，三种指令各两局。每次重新请求模型。不同配置可能同时改变程序解析范围，分组解读见博客。

| 表 4 配置 | experiment |
| --- | --- |
| baseline | libero/v2_baseline |
| 合并动作，等完整回复 | libero/p_synced |
| 同一提示，流式执行 | libero/p_full |
| 放宽只读解析 | libero/v2_full |
| 快速模型单独控制 | libero/v2_full_fast |
| 两份完整策略竞速 | libero/v2_full_race |
| 并行定位与规划 | glide/pilot_full |

另列[持续推进物理](../results/continuous.csv)与[留出初态复验](../results/heldout.csv)。后者在查看主测失败案例后固定分类规则，留出初态 20，任务本身已见。分类缓存与计入分类耗时的估算分开报告。两项实验都不计入主表。

## 资料来源

[OpenAI《Meet Skydive》](https://openai.com/index/meet-skydive/) 区分了新画面到点击的响应延迟和 OSWorld 2.1 整局用时。博客借此解释可重叠的工作，本项目没有评测 CUA。方法参考 [Freefall](https://github.com/walidboulanouar/freefall) 的流式命令执行，控制接口依赖 [HexaShell](https://github.com/HexaFuture/HexaShell/tree/a7a4914a99232dc06747298144422e67bf8301e1)。
