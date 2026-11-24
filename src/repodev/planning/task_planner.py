"""Turn request text into a checklist and a small, stable workflow."""

import re
from dataclasses import dataclass


_ITEM_PREFIX = re.compile(r"^(?:[-*+]\s+|\d+\.\s+|\d+[、)）]\s*|[一二三四五六七八九十]+、\s*)")
_BOUNDARIES = re.compile(
    r'`[^`\r\n]*`|“[^”\r\n]*”|"[^"\r\n]*"'
    r"|(?P<separator>[;；\r\n]+|[，,][ \t]*(?=并|同时|然后)|,[ \t]*(?:and|then)[ \t]+)",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TaskPlan:
    request: str
    requirements: tuple[str, ...]
    steps: tuple[tuple[str, str], ...]


def create_plan(request: str) -> TaskPlan:
    """Retain the request and split its explicitly separated requirement items."""
    request = request.strip()
    if not request:
        raise ValueError("A task request is required.")

    segments = []
    start = 0
    for match in _BOUNDARIES.finditer(request):
        if match.lastgroup == "separator":
            segments.append(request[start:match.start()])
            start = match.end()
    segments.append(request[start:])
    requirements = tuple(
        item for segment in segments if (item := _ITEM_PREFIX.sub("", segment.strip()).strip())
    ) or (request,)

    summary = "；".join(requirements)
    if len(summary) > 100:
        summary = summary[:99].rstrip() + "…"
    return TaskPlan(
        request=request,
        requirements=requirements,
        steps=(
            ("review_context", "读取仓库规范和项目说明"),
            ("establish_baseline", "记录修改前的测试基线"),
            ("implement", f"落实需求（{summary}）"),
            ("verify", "核验测试结果和 Git 差异"),
        ),
    )
