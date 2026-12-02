# RepoDev-Agent

RepoDev-Agent 是面向 Python 仓库的需求驱动开发助手。它从需求中整理验收条件和测试任务，读取仓库上下文，并在独立工作副本中生成候选补丁。运行记录包含任务状态、Git 差异、工具轨迹和验收证据。

执行引擎源码位于 `src/minisweagent/`，和 `src/repodev/` 下的项目工作流一起打包。需求驱动模式通过源码中的工具扩展接口注册限定范围的文件操作。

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

如果继续使用安装过 `mini-swe-agent` 发布包的旧虚拟环境，先卸载该发布包，再安装当前项目的 wheel，避免两个发行包写入同一个 `minisweagent` 模块目录。

```powershell
.\.venv\Scripts\python.exe -m pip uninstall mini-swe-agent
.\.venv\Scripts\python.exe -m pip install . --force-reinstall --no-deps --no-build-isolation
```

如果构建时的临时路径过长，可在当前 PowerShell 会话中将构建临时目录设到项目内，再重试 `pip install .`。

```powershell
$repoBuildTemp = Join-Path (Get-Location) '.repodev\tmp'
New-Item -ItemType Directory -Force -Path $repoBuildTemp | Out-Null
$env:TEMP = $repoBuildTemp
$env:TMP = $repoBuildTemp
```

## 需求驱动开发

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

## 任务跟踪演示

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
