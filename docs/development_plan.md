# RepoDev-Agent 分阶段开发计划

Phase 0 核对本地环境、固定版本的上游源码和主要接口。Phase 1 从 Windows 本机的最小验证开始。后续阶段按表中的验收条件推进，每阶段运行对应验证，保存结果、依赖变化和未完成事项，再更新 [开发日志](development_log.md)。

Phase 1 先验证了包接入。在 Phase 3 后，项目迁移到同仓库维护执行引擎源码和工具扩展。各阶段仍以流程证据和独立测试作为验收依据。

## 实施顺序

| 阶段 | 实施内容 | 验收证据 |
| --- | --- | --- |
| 0 · 调研 | 确认 Windows、Python、Git 和 VS Code。核对两个上游版本、许可证、Python 支持、源码接口和 Windows 限制。设计首期执行及后续隔离方案。 | [调研](research.md)、[架构](architecture.md)、本计划、[依赖分析](dependency_analysis.md) 和开发日志。 |
| 1 · 基础接入 | 创建 Python 3.11 虚拟环境，固定 [执行与测试依赖](dependency_analysis.md)。加入最小适配器和 `.env.example`，先用 Mock 模型与环境走通，再用已有凭据验证模型协议。 | Mock 下可接收任务、在专用副本产生预设修改并保存轨迹。真实调用单独留存模型、工具调用及可取得的用量。 |
| 2 · 规划与任务跟踪 | 建立任务步骤、状态和上下文。参考 OpenHands 的任务与仓库规范设计，通过 Python 3.11 的项目代码实现所需功能。 | 给定多步骤需求观察计划、已完成步骤、失败状态及可追溯的任务历史。验证规范缺失和内容过长的情况。 |
| 3 · 需求开发 | 实现 Development Workflow，读取现有模块和测试，生成并执行局部修改任务。 | 用 CSV 验证流程接线。课程功能案例使用 Packaging #885，交付解释、Git 差异和独立验收证据。 |
| 4 · 测试与 Bug 修复 | 根据需求或失败描述生成 pytest 用例，接入测试执行和结果解析。实现 Bug Fix Workflow，记录失败表现、修复差异和回归用例。 | 用 Click #2939 展示复现、修复和回归验证，报告分列生成测试与独立验收。 |
| 5 · Reflection | 加入失败证据、修复反馈和有限重试。收集每轮差异和结果，验证失败停止条件。 | 演示首次测试失败、反馈、修复及复验。另验证连续失败达到上限时报告真实结果。 |
| 6 · CLI 交付 | 整理 `develop`、`fix`、`task list`、`task show`、`report` 和 `--help`。保存和导出任务记录。 | 从干净虚拟环境执行两个示例并导出报告，报告可追溯到任务、轨迹、Git 差异和测试记录。 |
| 7 · 隔离与评测 | 复用上游 Docker 环境。在少量独立任务上验证执行隔离、基准接口和成本统计，再扩大对照实验。 | 容器配置、固定任务清单、模型配置、运行预算、评测结果和失败产物完整留存。 |
| 8 · 课程交付 | 完善 README、架构、安装和配置说明。整理实验对照、演示和课程报告。 | 以全新环境复现 README 步骤，报告区分上游能力、集成、新增功能与实测结果。课程 PR 按课程要求和用户授权处理。 |

## Phase 1 的实施步骤

1. 用已验证的 `python` 建立项目 venv，安装固定版本并记录解析后的依赖。用虚拟环境的解释器执行后续步骤，检查 `pip check` 和上游模块导入。
2. 在加载上游前设置项目内配置目录。记录模型标识、Base URL 配置入口、超时与预算。以提供方的环境变量传入 API Key，`.env.example` 使用占位值。上游轨迹会序列化 `model_kwargs`，所以该字典只保留非敏感配置。见 [LiteLLM 模型适配器](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/litellm_model.py#L27-L74) 和 [模型配置序列化](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/litellm_model.py#L156-L164)。
3. 对接 `DefaultAgent` 和轨迹保存。复用上游 `DeterministicToolcallModel`，配合 Mock 环境验证一次工具调用、观察反馈、正常退出和异常退出。输出任务 ID、模型来源和执行后端，并标记模拟用量。见 [上游测试模型](https://github.com/SWE-agent/mini-swe-agent/blob/v2.4.6/src/minisweagent/models/test_models.py#L160-L201)。
4. 在临时 Python 仓库演示预定义文件修改、差异和轨迹。先记录测试基线，再用专用测试执行器运行经过审查的 fixture。模型生成文件的真实执行需经过对应审查或使用隔离后端。
5. 有可用凭据后验证一次真实模型调用，检查所选模型、LiteLLM 适配和工具调用返回字段。再将真实模型与受控执行后端组合，在专用副本验证一次文件修改及对应 Git 差异。记录模型来源、执行后端、审查范围和用量。成本查询失败时记录未知，有模型定价数据后再计算。凭据、网络或模型协议阻塞时，保留已通过的 Mock 证据和待验证项。

## 仓库级案例

**功能开发 · Packaging #885。** 在已有环境标记中支持锁文件使用的 `extras` 和 `dependency_groups` 集合变量。集合成员比较遵循名称规范化，锁文件中缺省集合为空，并保留既有 `extra` 以及无效标记的行为。定位涉及标记词法分析和求值。给 Agent 的输入使用这个需求与基线仓库。 [需求](https://github.com/pypa/packaging/issues/885) · [基线 24.2](https://github.com/pypa/packaging/commit/d8e3b31b734926ebbcaff654279f6855a73e052f) · [参考实现 25.0](https://github.com/pypa/packaging/commit/f58537628042c7f29780b9d33f31597e7fc9d664)

**Bug 修复 · Click #2939。** 用 `CliRunner` 测试接受 `click.File('r')` 的命令，参数为 `-` 时，多行或空 stdin 在正常读完后报告 `Aborted!`。普通文件读取应继续成功，交互提示因没有输入而中止的行为也应保留。Agent 输入包含问题现象、基线与复现方式。 [问题](https://github.com/pallets/click/issues/2939) · [基线 8.2.1](https://github.com/pallets/click/commit/fd183b2ced1cb5857784fe7fb22f4982f671f098) · [参考修复](https://github.com/pallets/click/commit/2a0e3ba907927ade6951d5732b775f11b54cb766)

独立验收从指定检出目录加载源代码。把基线与参考提交检出到各自的临时目录，即可在仓库根目录运行以下命令。将最后一个参数换成对应的检出目录。验收代码与参考提交由评估方单独保管。

```powershell
python -I -B -X utf8 .\benchmarks\acceptance.py packaging-885 .\path-to-packaging-checkout
python -I -B -X utf8 .\benchmarks\acceptance.py click-2939 .\path-to-click-checkout
```

| 独立验收实测 | 基线 | 上游参考提交 |
| --- | --- | --- |
| Packaging #885 | 3 项缺失能力失败，2 项兼容性通过 | 5 项通过 |
| Click #2939 | 2 项 stdin 复现失败，2 项既有行为通过 | 4 项通过 |

仓库案例入口从固定归档建立工作副本，对源码和测试提供内容搜索与按行读取，源码可按唯一文本片段修改。候选输出统一保存 `baseline.json`、`changes.patch` 和 `trajectory.json`。审查补丁后，用补丁的 SHA-256 在从归档重新建立的完整仓库副本中执行独立验收。 [仓库案例入口](../benchmarks/run_case.py)

在项目根目录运行以下命令。归档使用固定下载地址，案例入口会校验 SHA-256。`run` 使用项目配置的模型服务生成候选补丁。

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
New-Item -ItemType Directory -Force .repodev\packaging-885, .repodev\click-2939 | Out-Null
Invoke-WebRequest 'https://codeload.github.com/pypa/packaging/zip/d8e3b31b734926ebbcaff654279f6855a73e052f' -OutFile .repodev\packaging-885\baseline.zip
Invoke-WebRequest 'https://codeload.github.com/pallets/click/zip/fd183b2' -OutFile .repodev\click-2939\baseline.zip
.\.venv\Scripts\python.exe .\benchmarks\run_case.py run packaging-885 --archive .repodev\packaging-885\baseline.zip
.\.venv\Scripts\python.exe .\benchmarks\run_case.py run click-2939 --archive .repodev\click-2939\baseline.zip
```

阅读候选运行目录中的 `changes.patch`。确认补丁后，用逐份审查确认的补丁摘要，执行对应案例的 `verify` 命令。结果写入 `reviewed-verification.json`。

```powershell
$run = '.repodev\swe-runs\develop-候选目录名'
$digest = (Get-FileHash -Algorithm SHA256 (Join-Path $run 'changes.patch')).Hash
.\.venv\Scripts\python.exe .\benchmarks\run_case.py verify packaging-885 --archive .repodev\packaging-885\baseline.zip --run-dir $run --reviewed-sha256 $digest
```

两组参考补丁均已通过 Agent 工具链离线回放和独立验收。真实模型现已生成候选，最新一轮 Packaging 的集合语义检查报错，Click 的候选在导入时失败。Click 的独立验收与生成回归测试分开记录，生成用例需在原版产生断言失败，并在修复版通过。原来的冒烟案例保留到两组真实模型候选都通过验收。 [实测记录](development_log.md#2026-12-13--phase-4-bug-修复与生成回归测试)

## Phase 7 评测与对照

| 评测 | 首次运行 | 记录 |
| --- | --- | --- |
| HumanEval | 固定原版题目文件，默认生成 5 题。每题导出一条只含续写的 `completion`，评分使用上游测试和项目统一的子进程执行器。 | 子集 `pass@1`、题目 ID、逐题结果、未生成以及超时数。 [HumanEval 试跑](#humaneval-试跑) |
| MBPP | 固定数据源码版本及题目 ID，从官方测试划分选择子集。记录提示示例以及给模型展示和保留的断言。 | 通过数、任务数、具体划分与提示配置。使用 [官方数据说明](https://github.com/google-research/google-research/blob/master/mbpp/README.md)。 |
| SWE-bench | 固定数据、Harness、容器镜像和预先选定的普通 Bug 样本，先验证补丁提交和官方判分，给每组分配独立运行 ID。 | 官方 resolved 结果、选定总数、已完成、基础设施错误、缺失预测及逐题日志。遵循 [官方评测说明](https://www.swebench.com/SWE-bench/guides/evaluation/) 和 [判分源码](https://github.com/SWE-bench/SWE-bench/blob/main/swebench/harness/grading.py)。 |
| 自定义任务 | 选 5–10 个 Python 功能需求。先固定仓库起点、验收标准和独立测试，再让各组实现。 | 功能成功率、测试通过率、逐任务差异、耗时和失败原因。 |

对照组使用原版 mini-SWE-agent 作为 Baseline。A 加入需求规划和任务管理，B 在 A 基础上加入自动测试生成，C 在 B 基础上加入 Reflection。以相同任务、仓库起点、环境、模型参数和整项运行预算做逐任务对照。总预算覆盖额外规划和反思调用，容器与外部测试配置保持一致。记录任务成功率、独立测试通过率、Token、工具调用和耗时。小样本按探索性结果呈现，写明分子、分母和失败情况。

### HumanEval 试跑

入口会核对数据的 SHA-256。默认使用 `HumanEval/0` 至 `HumanEval/4`，用 `reference` 检查上游参考答案和判分链路。`generate` 向现有 RepoDev 模型只发送题面，将一题一次的补全写入 `samples.jsonl`，并保存逐题工具轨迹和 `generation.json`。模型重复原始题面时，导出只保留题面之后的续写。 [固定数据版本](https://github.com/openai/human-eval/blob/6d43fb980f9fee3c892a914eda09951f772ad10d/data/HumanEval.jsonl.gz) · [上游判分逻辑](https://github.com/openai/human-eval/blob/6d43fb980f9fee3c892a914eda09951f772ad10d/human_eval/execution.py)

在已安装项目和 pytest 的环境下，从项目根目录运行。

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src'
$humanEvalPython = '.\.venv\Scripts\python.exe'
$humanEvalData = '.repodev\humaneval\HumanEval.jsonl.gz'
$humanEvalRun = '.repodev\humaneval\pilot-run'
New-Item -ItemType Directory -Force .repodev\humaneval | Out-Null
Invoke-WebRequest 'https://raw.githubusercontent.com/openai/human-eval/6d43fb980f9fee3c892a914eda09951f772ad10d/data/HumanEval.jsonl.gz' -OutFile $humanEvalData
& $humanEvalPython .\benchmarks\run_humaneval.py reference --data $humanEvalData --output .repodev\humaneval\reference.json
& $humanEvalPython .\benchmarks\run_humaneval.py generate --data $humanEvalData --output-dir $humanEvalRun
```

审查生成的 `samples.jsonl` 后再评分。需要测试其他题目时，在生成和评分命令中传入相同的 `--task-id`，可重复指定多个。评分报告保留逐题状态，缺样本或执行错误时不发布 `pass@1`。

```powershell
$humanEvalSamples = Join-Path $humanEvalRun 'samples.jsonl'
$humanEvalDigest = (Get-FileHash -Algorithm SHA256 $humanEvalSamples).Hash
& $humanEvalPython .\benchmarks\run_humaneval.py score --data $humanEvalData --samples $humanEvalSamples --reviewed-sha256 $humanEvalDigest --output (Join-Path $humanEvalRun 'score.json')
```

## 课程要求追踪

当前可用依据是工作区的《开发方案初稿》。下表逐项对应其中的项目要求，官方评分表和课程仓库提交细则待取得。

| 初稿条款 | 核对项 | 验收阶段 |
| --- | --- | --- |
| §一、§五 | Python CLI 完成需求开发与 Bug 修复，共用测试、有限反思和结果复验。 | 3–6 |
| §二、§四 | 核对上游版本、许可证和实际接口。模型和 Base URL 可换，密钥由环境提供，记录用量与成本。 | 0–1、8 |
| §三 | Windows 首期使用 Mock 和受控项目，外部项目和未知代码使用后期隔离后端。 | 0–1、7 |
| §六、§七 | 落地规划、状态、上下文、测试、Reflection 和报告，按实际需要划分模块。 | 1–6 |
| §八、§九 | 分阶段验收，完成小规模基准、独立功能验收和 Baseline/A/B/C 对照。 | 1–8 |
| §十、§十一 | 使用 Python 3.11+、类型标注和 pytest，维护独立项目仓库与阶段记录。远程推送和创建课程 PR 需用户同意。 | 1–8 |
| §十二、§十三 | 先完成上游源码调研、版本复核和本机探针，保留测试证据和阶段日志。 | 0–8 |
