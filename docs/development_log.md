# 开发日志

## 2026-11-24 · Phase 0 源码调研与开发计划

从《开发方案初稿》整理需求和验收条件。检查了 Windows 开发环境和受控子进程，核对两个上游的发布元数据、许可证和固定版本源码，形成架构和分阶段计划。初始化 `RepoDev-Agent` 的独立本地 Git 仓库，分支为 `main`。

### 本机探针

| 检查 | 结果 |
| --- | --- |
| 操作系统与终端 | x64，Windows 11 25H2，系统 build `26200.9974`。PowerShell Core `7.6.9`。使用注册表 `DisplayVersion` 与 build 核对，注册表 `ProductName` 和 Python 的平台名称显示 `Windows 10`。以 [微软的 Windows 11 发布版本表](https://learn.microsoft.com/en-us/windows/release-health/windows11-release-information) 中的 `26200` 系列为准。 |
| Python 与工具 | `python --version` 返回 `3.11.1`，解释器为 64 位，`venv` 可导入，`python -m pip --version` 返回 `22.3.1`。`py -0p` 未列出解释器，首期使用 `python`。当前解释器中 `python -m pytest --version` 返回 `No module named pytest`。 |
| Git | `git version 2.45.1.windows.1`。目录初始为空且没有仓库。Git 作者姓名和邮箱均已配置。 |
| VS Code | `code` 未在 PATH 中解析。通过开始菜单快捷方式定位 `Code.exe`，文件版本为 `1.145.2`。直接调用安装目录中的 CLI 时输出了相同版本，沙箱同时报告切换安装目录的 `EPERM`。 |
| Bash | `bash` 未在 PATH 中解析。Git 安装目录内有 Bash。沙箱内运行 `--version` 触发 MSYS `NtCreateDirectoryObject` 权限错误 `0xC0000022`，沙箱外只读版本检查成功，输出 `GNU bash 5.2.26`。 |
| Python 子进程 | 受控 `shell=True` 探针回显 `COMSPEC` 为 `C:\WINDOWS\system32\cmd.exe`。在项目目录中以参数列表、`shell=False` 和 5 秒超时运行固定 Python 命令，退出码 `0`。独立探针验证中文工作路径和 UTF-8 标准输出。 |

### 文档与依赖

- [源码调研](research.md) 记录执行依赖的固定版本、实际接口、配置和 Windows 限制。
- [依赖分析](dependency_analysis.md) 记录版本、许可证、OpenHands 源码对应关系和复用决策。
- [技术架构](architecture.md) 给出 Agent、执行、测试、反思和报告的边界，明确 Windows 首期与后续容器评测的证据要求。
- [开发计划](development_plan.md) 列出 Phase 0–8 的验收、课程要求追踪和小样本对照实验。
- 检查 5 份 Markdown 的 UTF-8 编码、标题、代码块闭合、空白及 19 处本地文档链接，全部通过。
- Phase 0 的验证范围是文档、源码和环境探针。Python 虚拟环境、依赖安装、pytest 执行和真实模型调用属于 Phase 1。模型提供方与工具调用兼容性待有凭据后验证。
- 当前课程要求依据工作区的初稿整理，官方评分细则和课程提交说明待取得。

### 固定版本源码复核

- 从 GitHub codeload 下载两个固定提交的源码归档，核对 mini-SWE-agent ZIP 注释和 OpenHands tar 归档 PAX 中的提交号。源码副本位于工作区的 `upstream-source/`。
- 对照本地文件修正源码引用的行号。Phase 1 的 Mock 使用随执行依赖提供的 `DeterministicToolcallModel`。OpenHands 的 `TaskTrackerTool` 工厂依赖 `ConversationState`，已在依赖分析中补充其状态、动作与持久化接口。

## 2026-11-24 · Phase 1 基础环境与执行适配

- 在 Windows x64 的 Python 3.11.1 虚拟环境安装 `mini-swe-agent==2.4.6`、LiteLLM `1.110.3` 和 pytest `9.2.0`。`requirements-win-py311.lock` 记录 88 个官方 PyPI wheel 的解析版本和 SHA-256。验证 `pip check`、无网络锁文件检查和三个上游类的导入。
- 新增 Python 包配置、模型设置、最小适配器、受控示例和 pytest 验证。适配器接收独立执行后端，复用 Agent 循环和确定性工具调用模型，记录退出状态和用量，并在保存轨迹前遮盖凭据。
- Windows 平台使用普通 wheel 安装，避开 Python 3.11 以系统码页读取 editable `.pth` 时的中文路径错误。沙箱构建使用项目内的短临时目录。示例 Git 命令启用长路径，解决默认 pytest 临时目录下的对象写入问题。

| 验证 | 结果 |
| --- | --- |
| 项目 pytest | `5 passed`。覆盖受控闭环、异常轨迹和凭据遮盖、拒绝未知操作、模型配置和缺失密钥。 |
| Mock 演示 | 上游确定性模型两次工具调用，`Submitted`。税额示例修改前 2 项测试中 1 项预期失败，修改后 2 项通过。保存轨迹、Git 差异和验收证据。 |
| DashScope 真实模型演示 | 使用 `dashscope/qwen3-coder-flash` 与北京接口。两次模型请求返回两次工具调用，`Submitted`，独立复测 2 项通过。输入 791 Token、输出 50 Token，共 841 Token，LiteLLM 估算 0.0003123 美元。 |

两种演示都在单独的 Git 示例副本中触发同一项预审查修改。运行证据分别留在 `.repodev/demo/` 和 `.repodev/demo-live/`，包含 `evidence.json`、`changes.patch` 和 `trajectory.json`。Phase 2 接下来实现多步骤计划、任务状态与仓库规范读取。

## 2026-11-24 · Phase 2 任务规划、状态和仓库上下文

- 增加确定性规划入口 `--plan-only`。已用包含 CSV 导出、中文支持和测试的需求验证，保留 3 个需求项并生成仓库规范、测试基线、实施、验收 4 个有序步骤。
- 根据 OpenHands 的任务列表和持久化设计实现本地 `TaskTracker`。每步保存状态、UTC 时间和证据，记录可重新加载。Windows 使用同目录重命名创建任务记录，解决工作区沙箱拒绝硬链接的问题。没有新增 Python 依赖。
- 增加有长度上限的仓库上下文读取。保存根目录指导文件和测试配置的来源与截断标记，并将演示仓库的指导文件与 README 作为执行输入。`task.json`、`context.json`、`trajectory.json` 和验收报告共用任务 ID。

| 验证 | 结果 |
| --- | --- |
| 项目 pytest 和依赖检查 | `18 passed`，`pip check` 通过。Windows 沙箱的路径重定向用例以模拟路径解析覆盖。 |
| 任务中止 | 模拟配置失败后，前两步保留 `completed`，实施标记 `failed`，验收标记 `skipped`。 |
| 安装后的 Mock 演示 | 4 步完成，持久化 8 次状态转换。Agent 两次工具调用后提交，修改前 1 项预期失败，修改后 2 项独立测试通过，保存 Git 差异。 |

完整验证产物位于 `.repodev/phase2-demo/calculator-4vhlzhou/`。Phase 3 将把当前计划、上下文和状态记录用于需求驱动的开发流程。

## 2026-11-25 · Phase 3 需求驱动开发

- 实现 `repodev.workflow.develop`，串联计划、仓库上下文、状态跟踪和执行适配器。生成需求简报、验收条件和测试任务，按明确范围构建 Git 工作副本并交付候选补丁。内置示例给用户管理模块增加 `export_users_csv`。
- 首次真实调用因上游默认 Bash 工具与受控文件后端不匹配而达到步数上限，后端拒绝了所有 shell 命令。经适配后向模型注册四个专用文件工具，并继续复用上游 LiteLLM 的消息、重试和成本接口。LiteLLM `1.110.3` 已在锁文件中，本阶段仅将它列为显式应用依赖。
- 自选 Python 项目的准备和修改只发生在独立工作副本。新生成的候选留待审查，内置示例仅执行预审查内容或与显式审查摘要匹配的候选。自动生成测试源码与通用 pytest 运行属于 Phase 4。

| 验证 | 结果 |
| --- | --- |
| 项目 pytest 和依赖检查 | `35 passed`，`pip check` 通过。 |
| 安装后的 Mock 开发流程 | 生成 5 项验收条件及 5 个测试任务。原项目 3 项功能测试预期失败，修改 `users.py` 后 4 项独立测试通过。产物位于 `.repodev/phase3-mock/develop-y12_c5ak/`。 |
| DashScope 真实模型 | `qwen3-coder-flash` 使用列文件、读文件、写文件、提交共 4 次工具调用，只改动 `users.py`。共 4,202 Token，LiteLLM 估算 0.00117468 美元。产物位于 `.repodev/phase3-live/develop-28lfrku6/`。 |
| 真实候选审查与复测 | 完整核对生成源码后，按该文件的 SHA-256 运行独立验收。中文、逗号和引号转义、空输入及既有行为 4 项均通过。原样补丁含行尾空格和缺少文件末尾换行，审查结果单独记在 `reviewed-verification.json`。 |

## 2026-12-02 · 执行引擎源码重构

- 导入 mini-SWE-agent `2.4.6` 的 74 个源码和资源文件，逐文件比对后提交基线 `8940716`。RepoDev-Agent 的 wheel 同时安装 `minisweagent` 和 `repodev`，包含引擎配置文件和随附许可证。锁文件去掉发布包条目，锁定剩余 87 项依赖。
- 在仓库内的 `LitellmModel` 源码中增加工具定义和动作解析器接口。需求开发把四个专用文件工具交给这个接口。原有循环继续负责模型请求和工具反馈，项目继续保存任务状态、Git 差异和独立验收结果。
- 当前 `.venv` 已安装源码版 wheel。在另建的干净虚拟环境按哈希安装锁定依赖，再安装同一个 wheel，确认 `minisweagent` 由 `repodev-agent` 发行包提供。

| 验证 | 结果 |
| --- | --- |
| 项目 pytest 和依赖检查 | 干净环境 `38 passed`，两个环境的 `pip check` 均通过。 |
| 安装后 CSV 演示 | 两个环境的演示均为 `verified`，干净环境产物位于 `.repodev/bundled-clean/develop-4k7g2w7e/`。 |
| 新工具接口 | 使用离线供应商响应走通列表、读取、写入、提交四次调用，4 项独立验收通过。产物位于 `.repodev/tool-interface-offline/develop-jt5dv9zv/`。 |
