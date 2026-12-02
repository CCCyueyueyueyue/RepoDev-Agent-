# RepoDev-Agent 分阶段开发计划

Phase 0 核对本地环境、固定版本的上游源码和主要接口。Phase 1 从 Windows 本机的最小验证开始。后续阶段按表中的验收条件推进，每阶段运行对应验证，保存结果、依赖变化和未完成事项，再更新 [开发日志](development_log.md)。

Phase 1 先验证了包接入。在 Phase 3 后，项目迁移到同仓库维护执行引擎源码和工具扩展。各阶段仍以流程证据和独立测试作为验收依据。

## 实施顺序

| 阶段 | 实施内容 | 验收证据 |
| --- | --- | --- |
| 0 · 调研 | 确认 Windows、Python、Git 和 VS Code。核对两个上游版本、许可证、Python 支持、源码接口和 Windows 限制。设计首期执行及后续隔离方案。 | [调研](research.md)、[架构](architecture.md)、本计划、[依赖分析](dependency_analysis.md) 和开发日志。 |
| 1 · 基础接入 | 创建 Python 3.11 虚拟环境，固定 [执行与测试依赖](dependency_analysis.md)。加入最小适配器和 `.env.example`，先用 Mock 模型与环境走通，再用已有凭据验证模型协议。 | Mock 下可接收任务、在专用副本产生预设修改并保存轨迹。真实调用单独留存模型、工具调用及可取得的用量。 |
| 2 · 规划与任务跟踪 | 建立任务步骤、状态和上下文。参考 OpenHands 的任务与仓库规范设计，通过 Python 3.11 的项目代码实现所需功能。 | 给定多步骤需求观察计划、已完成步骤、失败状态及可追溯的任务历史。验证规范缺失和内容过长的情况。 |
| 3 · 需求开发 | 实现 Development Workflow，读取现有模块和测试，生成并执行局部修改任务。 | 受控用户管理项目支持 CSV 导出。示例包含中文输入和输出，交付 Git 差异与需求验收记录。 |
| 4 · 测试与 Bug 修复 | 根据需求或失败描述生成 pytest 用例，接入测试执行和结果解析。实现 Bug Fix Workflow，记录失败表现、修复差异和回归用例。 | CSV 用例覆盖正常、边界与异常输入。登录 TypeError 示例在修复前失败、修复后通过，报告分列生成测试与独立验收。 |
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

## Phase 7 评测与对照

| 评测 | 首次运行 | 记录 |
| --- | --- | --- |
| HumanEval | 固定官方 Harness 和题目文件版本，先筛选固定小样本。每题提交一个只含补全的 `completion`，用按任务 ID 对齐的子集题目文件和 JSONL 补全作为输入。在隔离环境执行生成代码。 | `pass@1`、任务数、超时与逐题结果。使用 [官方 Harness](https://github.com/openai/human-eval#usage) 和 [评测源码](https://github.com/openai/human-eval/blob/master/human_eval/evaluation.py)。 |
| MBPP | 固定数据源码版本及题目 ID，从官方测试划分选择子集。记录提示示例以及给模型展示和保留的断言。 | 通过数、任务数、具体划分与提示配置。使用 [官方数据说明](https://github.com/google-research/google-research/blob/master/mbpp/README.md)。 |
| SWE-bench | 固定数据、Harness、容器镜像和预先选定的普通 Bug 样本，先验证补丁提交和官方判分，给每组分配独立运行 ID。 | 官方 resolved 结果、选定总数、已完成、基础设施错误、缺失预测及逐题日志。遵循 [官方评测说明](https://www.swebench.com/SWE-bench/guides/evaluation/) 和 [判分源码](https://github.com/SWE-bench/SWE-bench/blob/main/swebench/harness/grading.py)。 |
| 自定义任务 | 选 5–10 个 Python 功能需求。先固定仓库起点、验收标准和独立测试，再让各组实现。 | 功能成功率、测试通过率、逐任务差异、耗时和失败原因。 |

对照组使用原版 mini-SWE-agent 作为 Baseline。A 加入需求规划和任务管理，B 在 A 基础上加入自动测试生成，C 在 B 基础上加入 Reflection。以相同任务、仓库起点、环境、模型参数和整项运行预算做逐任务对照。总预算覆盖额外规划和反思调用，容器与外部测试配置保持一致。记录任务成功率、独立测试通过率、Token、工具调用和耗时。小样本按探索性结果呈现，写明分子、分母和失败情况。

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
