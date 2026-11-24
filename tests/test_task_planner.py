import pytest

from repodev.planning.task_planner import create_plan


def test_plan_preserves_chinese_bullets_as_requirements():
    text = "1. 增加 CSV 导出\n- 支持中文姓名\n三、为导出结果补充测试。"

    plan = create_plan(f"\n{text}\n  ")

    assert plan.request == text
    assert plan.requirements == ("增加 CSV 导出", "支持中文姓名", "为导出结果补充测试。")
    assert tuple(step_id for step_id, _ in plan.steps) == (
        "review_context",
        "establish_baseline",
        "implement",
        "verify",
    )
    assert all(requirement in plan.steps[2][1] for requirement in plan.requirements)


def test_plan_separates_clauses_and_preserves_inline_literals():
    plan = create_plan('支持 `Alice;Bob`，并验证 “张三；李四”；Save "x;y", then write tests.')

    assert plan.requirements == ("支持 `Alice;Bob`", "并验证 “张三；李四”", 'Save "x;y"', "write tests.")


def test_plan_keeps_an_ordinary_sentence_intact():
    text = "Sort the results by date, name and status."

    assert create_plan(text).requirements == (text,)


def test_plan_preserves_terms_starting_with_a_chinese_connector():
    plan = create_plan("重写任务队列，并发任务上限为 8")

    assert plan.requirements == ("重写任务队列", "并发任务上限为 8")


def test_plan_rejects_blank_request():
    with pytest.raises(ValueError, match="task request"):
        create_plan(" \n\t ")
