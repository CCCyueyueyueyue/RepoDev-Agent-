# Phase 0 源码调研

核对日期为 2026-11-24。mini-SWE-agent 采用 GitHub 标为 Latest 的 `v2.4.6`，发布页指向 `a83fcae`，PyPI 安装版本为 `mini-swe-agent==2.4.6`。源码声明 Python `>=3.10`，许可证为 MIT。本机 Python 3.11.1 满足版本下限，依赖解析和实机导入将在 Phase 1 验证。见 [GitHub 发布页](https://github.com/SWE-agent/mini-swe-agent/releases/tag/v2.4.6)、[PyPI 版本](https://pypi.org/project/mini-swe-agent/2.4.6/)、[打包配置](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/pyproject.toml) 和 [MIT 许可证](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/LICENSE.md)。

OpenHands SDK `v1.63.1` 同样采用 MIT，发布包要求 Python `>=3.12`。第一版参考其任务、上下文和验收设计，保留 Python 3.11，源码对应关系见 [依赖分析](dependency_analysis.md)。来源为 [OpenHands 发布页](https://github.com/OpenHands/software-agent-sdk/releases/tag/v1.63.1) 和 [OpenHands PyPI 版本](https://pypi.org/project/openhands-sdk/1.63.1/)。

## mini-SWE-agent 实际接口

| 源码模块 | 观察到的接口与 Phase 1 接入方式 |
| --- | --- |
| Agent | `DefaultAgent(model, env, **agent_config)` 通过 `run(task, **kwargs)` 执行，返回终态 `extra` 字典。内层读取助手消息中的 `extra.actions`，逐个调用 `env.execute(action)`，由模型生成工具观察消息。无须复制上游循环。见 [执行入口](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L88-L124) 和 [工具调用](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L154-L157)。 |
| 结构协议 | 构造函数使用结构化的 `Model` 和 `Environment` 协议。Mock 模型也要提供消息、观察和模板相关方法，环境提供 `execute`、`get_template_vars` 和 `serialize`。Mock 的行为使用可复现的固定动作和观察值。见 [协议定义](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/__init__.py)。 |
| 模型 | `LitellmModel` 把 `model_name`、消息、原生工具描述和 `model_kwargs` 交给 `litellm.completion`。解析结果放进消息的 `extra.actions`、`extra.response` 和成本字段。接入时验证所选提供方的工具调用，分别记录响应和执行后端。见 [LiteLLM 实现](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/litellm_model.py)。 |
| Mock 模型 | `DeterministicToolcallModel(outputs=...)` 按顺序返回预先准备的工具调用，并用上游的格式化器生成工具观察。Phase 1 的 Mock 验证复用这个类，环境负责返回固定观察并记录实际受控操作。轨迹里的模拟成本单独标记。见 [测试模型源码](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/test_models.py#L160-L201) 和 [上游测试用法](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/tests/agents/test_default.py#L83-L100)。 |
| 环境 | Local 与 Docker 的 `execute(action, cwd="", *, timeout=None)` 从动作字典读取 `command`，返回包含 `output`、`returncode` 和 `exception_info` 的结果。两个环境都可将特定完成信号转换为 `Submitted` 退出，项目工作流随后独立运行验收。见 [Local 源码](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/local.py) 和 [Docker 源码](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/docker.py)。 |
| 轨迹与预算 | `save(None)` 返回序列化字典，内容包括消息、退出状态、调用次数、成本、模型和环境配置。项目自行保存经过敏感字段检查的副本。源码包含调用数、成本与运行时间上限，工作流跨轮累计总预算。见 [上限和轨迹](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L130-L190)。 |
| CLI 和配置 | `mini` 由 Typer 入口加载并合并配置，用 `get_model`、`get_environment` 与 `get_agent` 构造运行实例，默认选择 `local` 环境和 `interactive` Agent。RepoDev CLI 使用自己的任务入口，适配层调用 Python 接口。见 [上游 CLI](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/run/mini.py#L54-L105)。 |
| SWE-bench | 上游批处理脚本选择数据集与每题镜像，执行任务并保存逐题轨迹与 `preds.json`。Phase 7 用它生成原版基线预测，再用 SWE-bench 官方 Harness 应用补丁和判分。见 [上游批处理源码](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/run/benchmarks/swebench.py) 和 [官方评测说明](https://www.swebench.com/SWE-bench/guides/evaluation/)。 |

### 配置与状态

上游包导入会初始化全局配置目录和加载 `.env`。Phase 1 在导入前设置项目内的 `MSWEA_GLOBAL_CONFIG_DIR`，由环境传入提供方密钥。模型接口通过 `model_kwargs` 接收可公开的 Base URL 等参数，该字段会随配置序列化。成本从上游响应或提供方数据取得，缺项单独记录。见 [初始化实现](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/__init__.py) 和 [模型配置及序列化](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/litellm_model.py)。

上游 `Submitted` 表示 Agent 给出了提交内容。项目成功状态由独立测试、Git 差异审查和原始需求共同决定。Reflection 跨轮保留受控项目的修改、原始验收条件与结构化失败反馈，每轮构造新的运行实例。见 [架构](architecture.md)。

## Windows 原生限制与结论

- `LocalEnvironment` 以 `Popen(..., shell=True)` 运行并继承宿主环境，本机同类调用解析到 `cmd.exe`。默认任务命令面向 Bash，目录参数用于设置工作目录。源码在 POSIX 上终止进程组，Windows 上只调用 `process.kill()`。见 [LocalEnvironment](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/local.py#L24-L92)。
- 本机 Git Bash 在 Codex 沙箱内报 MSYS 权限错误，沙箱外 `--version` 成功。固定参数的 Python 子进程探针通过，且中文工作区路径与 UTF-8 输出经过单独验证。具体命令和边界见 [本机探针](development_log.md#本机探针)。
- 首期组合为 Python 3.11、固定版本 Agent、Mock 模型和 Mock 环境，另用固定参数验证已审查的项目副本。待获取可用凭据后补真实模型用例。未知项目和外部评测后续使用隔离执行，优先在现有 Ubuntu/Docker 中验证上游容器后端。`DockerEnvironment` 启动和执行使用参数列表，其清理实现依赖 POSIX shell，容器回收需要纳入后期验收。见 [技术架构](architecture.md) 和 [Docker 后端](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/docker.py#L74-L157)。

## 归属与待验证项

Agent 循环、模型调用、环境协议、命令执行、轨迹和上游基准运行器沿用 mini-SWE-agent。RepoDev-Agent 的增量为需求与 Bug 工作流、任务状态、测试验收、反思和统一报告。分阶段验证以文档中列出的 Mock、真实模型和独立验收证据为准。当前核对范围为发布元数据、源码和本机探针。见 [阶段验收](development_plan.md)。
