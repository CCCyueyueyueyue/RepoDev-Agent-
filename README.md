# RepoDev-Agent

RepoDev-Agent 是面向 Python 仓库的需求驱动开发助手。它从需求中整理验收条件和测试任务，读取仓库上下文，并在独立工作副本中生成候选补丁。运行记录包含任务状态、Git 差异、工具轨迹和验收证据。

日常开发从 `src/repodev/` 开始。`workflow/` 编排需求开发，`planning/`、`context/` 和 `tracking/` 负责需求、仓库上下文和任务状态。`agent/` 把这些信息交给引擎，`execution/` 提供工作副本的文件操作和验收所需的固定命令。

`src/sweagent/` 随项目安装，包含基于 mini-SWE-agent 2.4.6 的执行循环、模型客户端和通用后端。它的 `run/` 保存引擎自己的命令行和基准工具。目录职责见[技术架构](docs/architecture.md)，上游版权见[引擎许可证](src/sweagent/LICENSE.md)。

`.venv/` 保存安装后的模块，`build/` 和 `*.egg-info` 由打包生成，`.repodev/` 保存运行记录。

## Windows 开发环境

在 `RepoDev-Agent` 目录中使用 Python 3.11 和 Git。PowerShell 命令如下。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install pip==26.3
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-win-py311.lock
.\.venv\Scripts\python.exe -m pip install . --no-deps --no-build-isolation
.\.venv\Scripts\python.exe -m pip check
```

Python 3.11 在部分 Windows 中文路径下用系统码页读取 editable 安装的 `.pth` 文件。这里使用普通 wheel 安装。修改代码后可用 `pip install . --force-reinstall --no-deps --no-build-isolation` 更新虚拟环境中的程序。

开发时可先设置 `$env:PYTHONPATH = Join-Path (Get-Location) 'src'`，让同一 PowerShell 会话里的演示直接运行刚修改的源码。构建 wheel 时使用干净的源码副本，避免旧 `build/` 中的模块混入安装包。

如果构建时的临时路径过长，可在当前 PowerShell 会话中将构建临时目录设到项目内，再重试 `pip install .`。

```powershell
$repoBuildTemp = Join-Path (Get-Location) '.repodev\tmp'
New-Item -ItemType Directory -Force -Path $repoBuildTemp | Out-Null
$env:TEMP = $repoBuildTemp
$env:TMP = $repoBuildTemp
```

## 课程演示案例

| 类型 | 真实仓库任务 | 独立验收 |
| --- | --- | --- |
| 功能开发 | 为 Packaging 的环境标记解析和求值增加 PEP 751 的 `extras` 与 `dependency_groups` 集合语义。 [Packaging #885](https://github.com/pypa/packaging/issues/885) | 5 项，检查集合成员、名称规范化、空集合和既有行为。 |
| Bug 修复 | 修复 Click 的 `CliRunner` 读取模拟 stdin 时，在正常 EOF 误报中止的问题。 [Click #2939](https://github.com/pallets/click/issues/2939) | 4 项，检查多行与空 stdin、普通文件、交互提示 EOF。 |

两组验收都已在固定基线复现预期失败，参考补丁经 Agent 工具链回放后全部通过。真实模型验收进度和运行方式见[仓库级案例](docs/development_plan.md#仓库级案例)。

函数级代码生成可用 HumanEval 小样本验证。默认选定 `HumanEval/0` 至 `HumanEval/4`，使用单次生成计算样本 `pass@1`。 [HumanEval 试跑方式](docs/development_plan.md#humaneval-试跑)

## Bug 修复与回归测试

`repodev.workflow.fix` 先运行指定的已有失败测试，把失败用例标识交给模型，再生成源码修复和一份新的 pytest 回归文件。仓库案例入口对审查过的 Click 补丁做两类验证。独立验收检查整个行为，生成的回归测试在原版和修复版分别执行。 [仓库级案例](docs/development_plan.md#仓库级案例)

```powershell
.\.venv\Scripts\python.exe -m repodev.workflow.fix --help
```

## 需求驱动冒烟测试

在 `RepoDev-Agent` 目录运行内置的中文 CSV 导出示例。

```powershell
.\.venv\Scripts\python.exe -m repodev.workflow.develop
.\.venv\Scripts\python.exe -m repodev.workflow.develop --live
```

默认使用确定性模型验证预先审查的补丁。真实模型通过专用的文件工具查阅和修改副本，产生需要审查的候选。`.repodev/develop/` 中的运行目录包含 `requirements.json`、`task.json`、`context.json`、`baseline.json`、`changes.patch`、`trajectory.json` 和 `evidence.json`。状态 `verified` 表示独立测试通过，`candidate` 表示补丁已生成并等待审查。

也可以给专用测试项目指定需求和可操作的 Python 文件。`--edit-file` 可重复指定修改或创建的相对路径，`--read-file` 可增加只读源码。所选文件和限定长度的仓库规范可供真实模型读取。原项目的文件保留在原目录，候选写入运行目录下的 `project/`。

```powershell
.\.venv\Scripts\python.exe -m repodev.workflow.develop --live --repo .\example-copy --task "为用户增加 CSV 导出" --edit-file users.py
```

## 任务跟踪冒烟测试

```powershell
.\.venv\Scripts\python.exe -m repodev.demo
.\.venv\Scripts\python.exe -m pytest -q
```

默认使用确定性工具调用模型。每次运行在 `.repodev/demo/` 下创建独立副本，演示操作只在该副本生效。

| 产物 | 内容 |
| --- | --- |
| `task.json` | 计划、每步当前状态、时间和变更证据。 |
| `context.json` | 需求项和从仓库根目录读取的指导文件、测试设置及截断标记。 |
| `evidence.json`、`changes.patch` | 独立测试结果、验收条件和实际 Git 差异。 |
| `trajectory.json` | Agent 工具操作、工具反馈、退出状态、模型来源和用量。 |

可以单独为多步骤需求生成草案。该命令输出需求清单和有序阶段，适用于在运行前核对范围。

```powershell
.\.venv\Scripts\python.exe -m repodev.demo --plan-only "增加 CSV 导出；支持中文；为正常和异常输入补充测试"
```

真实模型可使用相同的受控副本。复制 `.env.example` 为 `.env`，按所选服务配置 `REPODEV_MODEL` 和对应环境变量。默认 `dashscope/qwen3-coder-flash` 读取 `DASHSCOPE_API_KEY`。`REPODEV_API_BASE` 可设为对应地域或工作空间的服务地址。[DashScope 模型与工具调用](https://help.aliyun.com/zh/model-studio/text-generation-model) · [接口与地域](https://help.aliyun.com/zh/model-studio/compatibility-of-openai-with-dashscope)

```powershell
.\.venv\Scripts\python.exe -m repodev.demo --live
```

真实模式会发起少量模型请求。结果报告列出工具调用、已取得的 Token 用量和成本估算。完成信号、实际文件变化和独立测试同时通过时，演示才返回成功。

## 项目文档

- [技术架构](docs/architecture.md)
- [开发计划](docs/development_plan.md)
- [开发日志](docs/development_log.md)
- [依赖版本与许可证](docs/dependency_analysis.md)
- [第三方接口调研](docs/research.md)
