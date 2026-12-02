# RepoDev-Agent 技术架构

RepoDev-Agent 面向 Python 仓库，当前提供需求开发和任务跟踪演示。项目工作流负责需求规划、仓库上下文、任务状态、工作副本和结果验收。普通 Bug 修复、测试生成和反思流程列入后续阶段。见 [开发计划](development_plan.md)、[接口调研](research.md) 和 [依赖分析](dependency_analysis.md)。

仓库直接维护 `src/minisweagent/` 下的执行引擎源码，和 `src/repodev/` 一起安装。文件工具的描述和参数转换从模型构造时传入，模型回复进入已有 Agent 执行循环，具体读写仍由受控后端处理。

## 工作流

```mermaid
flowchart TD
    U[CLI 输入仓库路径与任务] --> W[工作流与执行环境检查]
    W --> P[整理验收条件与任务计划]
    P --> A[Agent 执行适配器]
    A <--> E[执行后端]
    A --> T[运行测试并审查 Git 差异]
    T --> R{验收结果}
    R -->|可修复且预算充足| F[保存证据并生成修复反馈]
    F --> A
    R -->|通过或达到停止条件| O[保存任务状态与报告]
```

需求开发先把用户描述转换为可检查的输入、输出、限制和验收条件。计划中的 Bug 修复会收集失败输出或堆栈，并在受控环境能够复现时保存修复前结果。设计上两种模式共用执行适配器和任务记录格式。

## 模块与上游接口

| 模块 | 职责与边界 |
| --- | --- |
| CLI 与工作流 | 解析仓库路径、任务内容、模式和配置。统一安排规划、Agent 执行、验证、反思和报告。内部工具调用循环沿用引擎的 `DefaultAgent`。 |
| 规划与任务状态 | Phase 2 从用户需求提取条目，生成仓库上下文、测试基线、实施和验收四步。`TaskTracker` 在单次运行的 `task.json` 中保存计划和状态历史，按证据更新 `pending`、`in_progress`、`completed`、`failed` 或 `skipped`。 |
| 仓库上下文 | Phase 2 优先读取仓库根目录的 `AGENTS.md`、`CONTRIBUTING.md`、测试配置和 README。渲染内容有长度上限，`context.json` 记录保留文本、来源及截断状态。执行时把仓库资料作为 Agent 的参考输入。 |
| Agent 适配器 | 从仓库内的执行引擎构造 `DefaultAgent(model, env, **agent_config)` 并执行 `run(task, **kwargs)`。用 `save(None)` 获取轨迹，记录提交、限制和错误等退出信息。工作流依据独立验收决定任务结果。 |
| 执行后端 | 提供与上游 `Environment.execute(action)` 相符的入口。首期注入脚本化 Mock 环境，后续复用 `DockerEnvironment`。宿主机受控测试由单独的测试执行器负责。 |
| 测试生成、执行与解析 | 将需求验收条件或 Bug 复现证据交给 Agent 生成 pytest 用例，审查后纳入候选修改。建立测试基线，执行允许的 pytest 命令并保存退出码、耗时和摘要。可用 JUnit XML 提取收集数量、失败与跳过情况，测试未收集、超时和环境错误单独记录。留存独立验收结果及其来源。 |
| Reflection | 汇总测试失败、相关差异和未达成的验收条件。向下一轮 Agent 提供聚焦的修复任务。默认最多追加三轮，且每轮都受整个任务的时间、工具调用和模型用量预算约束。 |
| 报告与历史 | 记录任务 ID、输入、后端、模型、退出状态、每轮证据、Git 差异、轨迹、Token、成本、工具调用和耗时。凭据只出现在模型调用配置中，报告写入前检查敏感字段。 |

适配器与各模块以任务 ID 串联。每轮新建 `DefaultAgent`，因为 `run()` 会重置消息，但实例仍保存计数、模板变量和起始时间。任务总预算由工作流累计。上游 `output_path` 设为 `None`，适配器用 `save(None)` 获取轨迹并检查敏感字段后保存。下一轮从同一工作副本读取前序修改。测试未通过而预算用尽时输出失败结果、最后一次测试和现有差异。模型退出、测试状态和最终任务状态分别记录。见 [Agent 执行](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L88-L124) 和 [轨迹保存](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/agents/default.py#L159-L190)。

Phase 2 的 `--plan-only` 根据显式需求条目和分隔符生成确定性草案。每次演示分配一个任务 ID，贯穿计划、上下文、轨迹和验收证据。任务记录支持重新读取和查看历史，状态由该次运行的工作流单独写入。运行因异常中止时保留已完成步骤和失败原因，对未进入的步骤标记 `skipped`。

Phase 3 的开发工作流将需求条目映射为验收条件和测试任务。内置 CSV 项目提供独立验收。自选项目按明确指定的 Python 文件建立 Git 基线副本，标注哪些路径可读、可写或待创建。真实模型注册列文件、读文件、写文件、提交四种专用工具，工具调用交给受控后端执行。生成的 Python 保存在工作副本中，首次出现的候选留待审查。CSV 示例可对审查时核对过摘要的确切文件内容执行固定验收。

## Windows 首期执行策略

1. 在项目内使用 Python 3.11 的 `venv`。通过实际 `python` 路径创建并调用虚拟环境。执行适配器在导入依赖前将 `MSWEA_GLOBAL_CONFIG_DIR` 定位到项目内受控目录，配置实例与任务输出各自独立。
2. Windows 默认运行脚本化 Mock 模型和 Mock 环境，可先验证 Agent 的运行、工具观察、轨迹、失败处理和退出映射。代码改动示例使用专用临时项目副本和预定义文件操作，覆盖中文路径、输出和用例内容。报告标注 `mock`。
3. 获得模型凭据后，先单独验证模型响应是否符合上游工具调用协议。真实模型与 Mock 执行环境组合验证时，单独标注模型和执行后端，Mock 观察保持可追溯。遇到不支持的操作即返回明确的拒绝或失败，不伪造执行结果。
4. 对已审查的自有小项目，用已定位的 Python 和 Git 可执行文件运行固定参数列表，设置工作目录、超时和最小所需环境。任何来自模型的未审查脚本和测试文件都先留作待审核产物。项目目录与参数校验只能约束应用自身的入口，宿主机执行 Python 测试时仍依赖对测试代码和源代码的审查。
5. 后期将未知项目与外部评测迁入容器。复用上游容器后端，验证工作区范围、资源、超时和网络限制，容器环境与模型密钥分离。上游 `cleanup()` 使用 POSIX shell 语法，Phase 7 优先在现有 Ubuntu/Docker 环境验证容器启动、命令执行和回收。以实际容器配置和验证结果作为启用依据。见 [DockerEnvironment 源码](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/docker.py#L74-L157)。

本机 `subprocess.run(..., shell=True)` 探针解析到 `cmd.exe`，固定参数的 `shell=False` 探针成功。Git for Windows 自带 Bash 5.2.26，在 Codex 沙箱内出现 MSYS 权限错误，沙箱外的 `--version` 检查成功。上游 `LocalEnvironment` 使用 `shell=True` 并继承宿主机环境，Windows 超时分支只结束启动的子进程，因此 Windows 首期采用 Mock 和受控验证。Git Bash 的版本检查只验证二进制能启动。详见 [本机验证记录](development_log.md) 和 [固定版本的 LocalEnvironment](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/environments/local.py)。

## 验收与产物

- 任务开始前记录仓库起点。使用临时副本保存修改并生成 Git 差异，报告纳入新文件。任务步骤的完成状态对应文件、退出码或测试记录。
- 将 Agent 生成测试与独立验收测试的收集数和结果分开记录。独立测试由任务作者准备，评估前对 Agent 隐藏。测试配置、验收文件或执行方式出现意外改动时，报告列出变化并暂停成功判定。
- 区分 `pending`、`running`、`succeeded`、`failed`、`blocked` 等任务状态。独立验证未执行时记录原因和验证范围，例如仅完成接口 Mock、等待凭据或测试环境不可用。
- CLI 的 `develop` 和 `fix` 创建运行记录，`task list`、`task show` 和 `report` 使用同一份任务记录。首期设计一个本地 JSON 记录加轨迹、差异和测试输出文件，具体字段在 Phase 1 随适配器的实际返回值定型。
