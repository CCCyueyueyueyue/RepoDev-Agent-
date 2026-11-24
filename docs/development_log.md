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

- [源码调研](research.md) 记录 mini-SWE-agent 的固定版本、实际接口、配置和 Windows 限制。
- [依赖分析](dependency_analysis.md) 记录版本、许可证、OpenHands 源码对应关系和复用决策。
- [技术架构](architecture.md) 给出 Agent、执行、测试、反思和报告的边界，明确 Windows 首期与后续容器评测的证据要求。
- [开发计划](development_plan.md) 列出 Phase 0–8 的验收、课程要求追踪和小样本对照实验。
- 检查 5 份 Markdown 的 UTF-8 编码、标题、代码块闭合、空白及 19 处本地文档链接，全部通过。
- Phase 0 的验证范围是文档、源码和环境探针。Python 虚拟环境、依赖安装、pytest 执行和真实模型调用属于 Phase 1。模型提供方与工具调用兼容性待有凭据后验证。
- 当前课程要求依据工作区的初稿整理，官方评分细则和课程提交说明待取得。
