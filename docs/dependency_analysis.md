# Phase 0 依赖与组件分析

核对日期为 2026-11-24。发布版本以 GitHub Releases 和 PyPI 为依据，组件位置以相应版本的实际源码为依据。

## 版本与许可证

| 项目 | 核对结果 | 首期决策 |
| --- | --- | --- |
| mini-SWE-agent | 最新稳定发布 `v2.4.6`，提交 `a83fcae82d2a08f0ee0c688f9d137b3566c097f8`，Python `>=3.10`，MIT。源码直接依赖 PyYAML、Jinja2、Pydantic 2、LiteLLM、Typer 和 `datasets` 等。见 [发布页](https://github.com/SWE-agent/mini-swe-agent/releases/tag/v2.4.6)、[PyPI](https://pypi.org/project/mini-swe-agent/2.4.6/)、[依赖声明](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/pyproject.toml) 和 [许可证](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/LICENSE.md)。 | Python 3.11 中安装精确的 `mini-swe-agent==2.4.6`，使用其 Python API，Phase 1 记录传递依赖解析和 `pip check` 结果。 |
| OpenHands Software Agent SDK | 最新稳定发布 `v1.63.1`，提交 `722e5d403cf75d4e032b79296cfaf178f8678a93`，`openhands-sdk` 发布包要求 Python `>=3.12`。MIT。直接依赖包含 LiteLLM、Pydantic、FastMCP、ACP 及 Bash 语法解析组件。见 [发布页](https://github.com/OpenHands/software-agent-sdk/releases/tag/v1.63.1)、[PyPI](https://pypi.org/project/openhands-sdk/1.63.1/)、[依赖声明](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/pyproject.toml) 和 [许可证](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/LICENSE)。 | 本机 Python 3.11.1 低于发布要求。Phase 2 实现必要的轻量功能，参考 OpenHands 的组件边界和状态设计。 |

mini-SWE-agent 的应用期依赖与 `dev`、`full` 等 extras 分开。Phase 1 从基础包和项目自身的 pytest 开始。传递依赖解算以 Python 3.11 的安装环境为准，上游顶层版本、解析版本和解释器版本一并记录。SWE-bench Harness 和其他评测依赖在 Phase 7 的隔离环境固定。见 [mini-SWE-agent 打包配置](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/pyproject.toml)。

项目文档记录所用上游版本、许可证和来源。将来如复制或修改上游源码，保留对应版权及 MIT 许可声明并记录差异。本期保留源码引用。见 [mini-SWE-agent LICENSE](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/LICENSE.md) 与 [OpenHands LICENSE](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/LICENSE)。

## OpenHands 组件与适配决策

| 组件 | 固定版本的源码结构 | RepoDev-Agent 接入方式 |
| --- | --- | --- |
| TaskTrackerTool | `TaskTrackerAction` 用 `view` 查询任务列表，用 `plan` 提交完整任务列表。状态为 `todo`、`in_progress`、`done`。`TaskTrackerTool.create` 通过 SDK 的 `ConversationState` 获取持久化目录，执行器可把状态写到 `TASKS.md`。见 [任务与动作定义](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-tools/openhands/tools/task_tracker/definition.py#L29-L70)、[执行器](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-tools/openhands/tools/task_tracker/definition.py#L166-L198) 和 [工具构造](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-tools/openhands/tools/task_tracker/definition.py#L294-L320)。 | Phase 2 参考计划列表与状态持久化，用本地任务记录实现步骤状态和历史，并记录失败与跳过。工作流根据工具观察、Git 差异和测试结果更新状态。 |
| Skills 与 AgentContext | `AgentContext` 位于 SDK 的 context 模块，Skill 相关内容与触发条件是独立定义，SDK 还有动态命令执行入口。见 [AgentContext](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/context/agent_context.py)、[Skill](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/skills/skill.py) 和 [动态内容执行模块](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/skills/execute.py)。 | Phase 2 在项目启动时读取范围内适用的 README 与仓库规范，记录每份规则的来源和保留长度。仓库规范作为静态上下文注入。 |
| Condenser | SDK 定义 `CondenserBase`、`RollingCondenser`、`LLMSummarizingCondenser` 及专用的 condensation 事件。见 [基类](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/context/condenser/base.py)、[摘要实现](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/context/condenser/llm_summarizing_condenser.py) 和 [事件模型](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/event/condenser.py)。 | 首版为任务、规则和失败反馈设置长度上限，保留完整轨迹作本地证据。复杂的语义压缩在有实测上下文瓶颈时另行评估。 |
| Critic | `CriticBase.evaluate` 接收 SDK 的 `LLMConvertibleEvent` 序列及可选的 Git patch，返回 `CriticResult`。`CriticMixin` 位于 Agent 包内，已提供结束状态和空补丁等实现。见 [Critic 接口](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/critic/base.py#L57-L109)、[结果类型](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/critic/result.py) 和 [Agent 集成](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/agent/critic_mixin.py)。 | Phase 5 在 mini-SWE-agent 外层依据 pytest、Git 差异和验收条件检查结果。工作流用确定的失败信息决定追加修复轮次和终态。 |
| Workspace | SDK 具有 `BaseWorkspace`、本地实现及远程实现，工作区命令与文件操作有各自的结果模型。见 [BaseWorkspace](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/workspace/base.py)、[LocalWorkspace](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/workspace/local.py) 和 [结果模型](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-sdk/openhands/sdk/workspace/models.py)。 | 在项目层保留受控工作副本与执行边界，直接对接 mini-SWE-agent 的环境协议。首期运行 Mock，后期复用 Docker 后端。 |
| 工具调用 | OpenHands 的任务工具使用类型化 Action 与 Observation。mini-SWE-agent 则将模型消息中解析出的动作传给环境，再委托模型格式化观察。见 [OpenHands 任务工具](https://github.com/OpenHands/software-agent-sdk/blob/v1.63.1/openhands-tools/openhands/tools/task_tracker/definition.py) 和 [mini-SWE-agent 执行路径](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L154-L157)。 | 各自使用不同的动作和观察契约。项目把任务状态作为工作流数据，使用 mini-SWE-agent 工具消息传递操作结果。 |

## Windows 兼容性与验证状态

OpenHands 的发布元数据已足以判断当前 Python 3.11 环境无法安装这一版本。SDK 在 Windows 与 Python 3.12 组合下的运行状态待实测。mini-SWE-agent 的 Python 版本要求与本机匹配，原生 LocalEnvironment 的 shell、环境继承和超时行为已有源码与宿主探针对照。具体后端验证路径见 [源码调研](research.md) 与 [架构](architecture.md)。

Phase 1 的依赖验收包括安装版本核对、`pip check`、固定包导入、Mock 消息往返和轨迹保存。可用模型凭据是端到端模型验证的前提。Phase 0 记录版本与源码，运行验证范围见 [开发日志](development_log.md)。
