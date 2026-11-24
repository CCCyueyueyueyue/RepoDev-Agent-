import json

import pytest

from repodev.planning.requirements import analyze_requirements


def test_csv_requirement_keeps_stated_outcomes_and_links_test_tasks():
    request = (
        "为用户管理项目新增 export_users_csv(users)，输入 User 列表并返回 CSV 字符串，列名为 name,email；"
        "保留中文姓名；正确转义字段中的逗号和双引号；空列表时仅输出表头；保持现有 User 和 format_user 行为"
    )

    brief = analyze_requirements(request)
    snapshot = brief.snapshot()

    assert snapshot["request"] == request
    assert [criterion["expected"] for criterion in snapshot["acceptance_criteria"]] == snapshot["requirements"]
    assert "name,email" in snapshot["requirements"][0]
    assert [task["category"] for task in snapshot["test_tasks"]] == [
        "normal", "compatibility", "boundary", "boundary", "compatibility",
    ]
    assert [task["criterion_id"] for task in snapshot["test_tasks"]] == [
        criterion["id"] for criterion in snapshot["acceptance_criteria"]
    ]
    assert json.loads(json.dumps(snapshot, ensure_ascii=False)) == snapshot


@pytest.mark.parametrize("request_text", ["用正常输入和异常输入验证 CSV 导出", "Test CSV for valid and invalid inputs"])
def test_one_criterion_can_request_normal_and_error_checks(request_text):
    brief = analyze_requirements(request_text)

    assert [task.category for task in brief.test_tasks] == ["normal", "error"]
    assert {task.criterion_id for task in brief.test_tasks} == {brief.acceptance_criteria[0].id}


def test_plain_request_proposes_only_a_normal_check():
    brief = analyze_requirements("按创建时间排序")

    assert brief.acceptance_criteria[0].expected == "按创建时间排序"
    assert [task.category for task in brief.test_tasks] == ["normal"]


def test_missing_request_is_rejected_by_the_planner():
    with pytest.raises(ValueError, match="task request"):
        analyze_requirements(" \n\t ")
