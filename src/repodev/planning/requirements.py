"""Turn stated requirements into traceable acceptance and test tasks."""

import re
from dataclasses import asdict, dataclass
from typing import Literal

from repodev.planning.task_planner import TaskPlan, create_plan


TestCategory = Literal["normal", "boundary", "error", "compatibility"]

_CATEGORY_CUES: dict[TestCategory, re.Pattern[str]] = {
    "normal": re.compile(
        r"正常|典型输入|普通输入|\b(?:normal|valid)(?: (?:and|or) (?:invalid|malformed))? inputs?\b",
        re.IGNORECASE,
    ),
    "boundary": re.compile(
        r"边界|空(?:输入|值|列表|数据|集|记录|文件)|无(?:数据|记录)|逗号|引号"
        r"|\b(?:boundary|edge case|empty|quotes?|commas?)\b",
        re.IGNORECASE,
    ),
    "error": re.compile(
        r"异常(?:输入|参数|情况)|无效(?:输入|参数|数据)|非法(?:输入|参数|数据)|错误输入|拒绝|报错|抛出"
        r"|\b(?:invalid|malformed) (?:inputs?|data|records?)\b|\b(?:reject|raise)\b",
        re.IGNORECASE,
    ),
    "compatibility": re.compile(
        r"兼容|回归|中文|字符编码|既有|现有|保持|不变|不影响"
        r"|\b(?:compatible|compatibility|existing|regression|unicode|chinese|utf[- ]?8)\b",
        re.IGNORECASE,
    ),
}

_CATEGORY_CHECKS: dict[TestCategory, str] = {
    "normal": "用典型的有效输入核对输出或行为。",
    "boundary": "构造该需求列明的边界输入或特殊字段，核对对应结果。",
    "error": "构造该需求列明的异常输入，核对对应的错误行为。",
    "compatibility": "覆盖该需求列明的编码、兼容条件或既有接口，核对预期行为。",
}


@dataclass(frozen=True)
class AcceptanceCriterion:
    id: str
    expected: str


@dataclass(frozen=True)
class TestTask:
    id: str
    criterion_id: str
    category: TestCategory
    check: str


@dataclass(frozen=True)
class RequirementBrief:
    plan: TaskPlan
    acceptance_criteria: tuple[AcceptanceCriterion, ...]
    test_tasks: tuple[TestTask, ...]

    def snapshot(self) -> dict[str, object]:
        return {
            "request": self.plan.request,
            "requirements": list(self.plan.requirements),
            "acceptance_criteria": [asdict(criterion) for criterion in self.acceptance_criteria],
            "test_tasks": [asdict(task) for task in self.test_tasks],
        }


def analyze_requirements(request: str) -> RequirementBrief:
    """Keep each stated outcome and suggest check types from explicit wording."""
    plan = create_plan(request)
    criteria = tuple(
        AcceptanceCriterion(id=f"AC{index}", expected=item)
        for index, item in enumerate(plan.requirements, start=1)
    )
    tasks: list[TestTask] = []
    for criterion in criteria:
        categories = [category for category, cue in _CATEGORY_CUES.items() if cue.search(criterion.expected)]
        for category in categories or ["normal"]:
            tasks.append(TestTask(
                id=f"T{len(tasks) + 1}",
                criterion_id=criterion.id,
                category=category,
                check=_CATEGORY_CHECKS[category],
            ))
    return RequirementBrief(plan, criteria, tuple(tasks))
