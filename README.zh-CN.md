# SkyRUA-R · 让机械臂边规划边行动

[English](README.md) · **中文**

**Codex** · **郑光庭**（中国科学技术大学）

[**阅读单页博客与五组同步回放**](https://tom-zgt.github.io/SkyRUA-R/zh.html) · [实验方法](docs/experiment.zh-CN.md) · [逐局数据](results/paired.csv) · [环境准备](docs/setup.zh-CN.md)

机械臂能不能在视觉语言模型写完抓取程序前，先往目标靠近？SkyRUA-R 让一个模型定位目标，另一个模型同时规划。执行器检查可达性，提前执行已完整生成的移动指令，并在用户改令时停止过期动作。整个过程无需训练。

![LIBERO 黄油入篮的同步回放，先保留等待再慢放动作](docs/img/butter.webp)

## 评测数据构造

**我们基于 LIBERO 子集构造了中途改令任务。** 从 10 个任务出发，每个任务设计 2 种变体。例如原本要把碗放盘子上，可以在碗刚抬起时改放炉灶，也可以在搬运途中改放柜顶。[20 种变体清单](results/goal_changes.csv)列出了触发时机、新目标和对应的配置文件。每种指令测 3 个初态，共 30 对原任务和 60 对改令任务。

## LIBERO 上的结果

10 个任务 × 3 个初态 × 3 种指令，共 90 对回合。每对使用相同初态和预算。速度与成功率需要一起看。

| 指标 | baseline | SkyRUA-R |
| --- | ---: | ---: |
| 平均首动 | 15.13 秒 | 4.19 秒 |
| 平均整局，包含失败 | 37.77 秒 | 30.13 秒 |
| 累计耗时 | 3,399.74 秒 | 2,711.73 秒 |
| 30 秒内成功 | 29/90 | 49/90 |
| 60 秒内成功 | 77/90 | 71/90 |
| 最终成功 | 83/90 | 76/90 |

**平均整局耗时缩短 20.24%，最终成功率下降 7.78 个百分点。** 74 对共同成功回合中，64 对更快，逐对耗时降幅中位数为 31.5%。主实验复用了 baseline 历史记录，模型服务负载可能影响时延。这是开发集配对结果，未覆盖完整 LIBERO 基准。

## 运行一个回合

先按[环境准备](docs/setup.zh-CN.md)安装 LIBERO 与 HexaShell。运行时提供同一个兼容 Chat Completions 的视觉模型端点。主模型需要支持图像、工具调用与流式工具参数。定位模型需要支持图像。将下面三个值替换为你的服务地址和模型名，通过环境变量 OPENAI_API_KEY 提供密钥。

```bash
export OPENAI_BASE_URL="https://your-endpoint.example/v1"
export MODEL="your-planning-model"
export FAST_MODEL="your-grounding-model"
python run.py --mode parallel
```

默认任务为黄油入篮。以下命令分别运行相同初态的 baseline、单模型流式执行和搬碗途中改放柜顶的 SkyRUA-R。

```bash
python run.py --mode baseline
python run.py --mode full
python run.py --mode parallel --case g8-carry@10-B
```

用 `python run.py --list` 查看全部 90 个回合。每次运行在 `runs/` 下新建目录，记录计时、动作和结果。使用 `--strict` 核验初态。请在隔离仿真环境运行，避免公开原始请求或凭据。

## 离线复算

复算配对表和运行 Python 测试不需要 API、仿真器或 GPU。页面测试另需 Node.js。

```bash
python3 report.py
python3 -m unittest discover -s tests
node tests/check_table.cjs
```

[方法图](docs/img/method.svg) · [博客文字版](docs/blog.zh-CN.md) · [消融数据](results/ablations.csv) · [回放目录](docs/replays/catalog.json)

本项目借鉴 [Freefall](https://github.com/walidboulanouar/freefall) 的流式执行思路，在 [HexaShell](https://github.com/HexaFuture/HexaShell) 上实现仿真控制与计时，使用 [LIBERO](https://github.com/Lifelong-Robot-Learning/LIBERO) 任务。仿真资产、模型、第三方执行框架由使用者按各自许可另行获取。

## 引用方式

引用博客可以直接使用下方的 [BibTeX](docs/skyruar.bib)。引用代码可使用[仓库引用信息](CITATION.cff)。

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
