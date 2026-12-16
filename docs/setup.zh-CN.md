# 环境准备

[English](setup.md) · **中文** · [返回项目](../README.zh-CN.md)

## LIBERO

在隔离的 Linux x86_64 环境准备 Python 3.10、Git、OSMesa 和 libGL。以下命令在仓库根目录执行。原始任务文件、网关和模型均由使用者在自己的环境中提供。转换初态使用 PyTorch 的受限加载模式，只处理可信的官方文件。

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

脚本使用 LIBERO、robosuite 1.4.0、MuJoCo 3.2.3 和固定世界坐标增量控制。下载已在别处时，设置 `HEXASHELL_ROOT`、`LIBERO_ROOT`、`FAST_INIT_ROOT` 指向上述三个目录即可。仿真环境里关掉 GPU 可见性，模型服务独立运行。

`--smoke` 只验证已知短动作的流程，故意调用结束工具，不计任务成功。仿真器、素材版次和软件渲染差异可能影响初态。对比原数据时加 `--strict` 核验哈希。使用其他版本产生的结果请单列。运行日志可包含模型输出和图像，请在分享前检查。

## 推理服务

端点填写到 `/v1`，脚本会追加 `/chat/completions`。外部服务用 HTTPS。密钥只由上层客户端读取。双模型使用同一网关的两个模型名。单模型用 `--mode full`，强制等全包用 `--mode synced`，原提示等全包用 `--mode baseline`。返回非流式 JSON 的服务只能整包处理该次回复。核对 `calls.jsonl` 的增量记录与 `summary.json` 中真实执行的动作。

主测用同一网关上的 GPT-6.3-Astra 和 GPT-6.2-Sol-Plus。将 `MODEL` 设为主模型名，`FAST_MODEL` 设为首帧定位模型名。具体名称以服务端为准。本实验关闭了 SAM3。若自行部署模型，使用兼容的多模态 Chat Completions 端点即可。

## 可复现范围

本项目提供执行器、改令判定器、接口适配、指标与结果表。依赖和模型由使用者另行取得。已在预装环境验证过运行入口，并用本地 HTTP 回放核对三条 LIBERO 轨迹。尚未从空白操作系统完整重装依赖。API 模型、排队、缓存与采样都可能改变时延和动作。主实验使用分机中继，公开脚本默认在本机启动仿真子进程。

请在隔离的仿真环境下运行，只为模型客户端配置必要的凭据。请勿将此执行器连接到真实硬件。
