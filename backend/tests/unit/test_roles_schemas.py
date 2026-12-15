"""Sign-up, school and grade-level rules that need no database (spec 016 AC-1, AC-6, AC-8)."""

import uuid

import pytest
from pydantic import ValidationError

from app.api.schemas.auth import SignupIn
from app.api.schemas.schools import SchoolIn
from app.cli import grade_ids, parse_args
from app.db.models import EMIRATES, GRADE_LEVELS

SCHOOL = str(uuid.uuid4())


def body(**overrides: object) -> dict[str, object]:
    return {
        "email": "a@example.com",
        "password": "s3cret-pass",
        "role": "student",
        "school_id": SCHOOL,
        "class_ids": [str(uuid.uuid4())],
        **overrides,
    }


def test_grade_levels_pre_kg_to_grade_13() -> None:
    names = [name for _, _, name in GRADE_LEVELS]
    assert names[:3] == ["Pre-KG", "KG 1", "KG 2"]
    assert names[3:] == [f"Grade {n}" for n in range(1, 14)]
    assert [i for i, _, _ in GRADE_LEVELS] == list(range(1, 17))
    assert len({code for _, code, _ in GRADE_LEVELS}) == 16


def test_seven_emirates() -> None:
    assert len(EMIRATES) == 7
    assert "Dubai" in EMIRATES
    assert "Fujairah" in EMIRATES


def test_admin_cannot_sign_up() -> None:
    with pytest.raises(ValidationError):
        SignupIn.model_validate(body(role="admin"))


def test_student_needs_exactly_one_class() -> None:
    with pytest.raises(ValidationError):
        SignupIn.model_validate(body(class_ids=[]))
    with pytest.raises(ValidationError):
        SignupIn.model_validate(body(class_ids=[str(uuid.uuid4()), str(uuid.uuid4())]))


def test_teacher_may_pick_several_classes_but_not_twice() -> None:
    two = [str(uuid.uuid4()), str(uuid.uuid4())]
    assert len(SignupIn.model_validate(body(role="teacher", class_ids=two)).class_ids) == 2
    with pytest.raises(ValidationError):
        SignupIn.model_validate(body(role="teacher", class_ids=[two[0], two[0]]))


def test_school_input_checks_emirate_and_tidies_name() -> None:
    school = SchoolIn(name="  Al  Noor   School ", emirate="Sharjah", grade_level_ids=[1])
    assert school.name == "Al Noor School"
    with pytest.raises(ValidationError):
        SchoolIn(name="X School", emirate="Muscat", grade_level_ids=[1])
    with pytest.raises(ValidationError):
        SchoolIn(name="X School", emirate="Dubai", grade_level_ids=[])


def test_cli_parses_create_admin() -> None:
    args = parse_args(["create-admin", "--email", "boss@school.ae", "--name", "Boss"])
    assert (args.command, args.email, args.name, args.reset_password) == (
        "create-admin",
        "boss@school.ae",
        "Boss",
        False,
    )
    with pytest.raises(SystemExit):
        parse_args(["create-admin"])  # email is required


def test_cli_parses_people_and_schools() -> None:
    teacher = parse_args(
        ["create-teacher", "--email", "t@s.ae", "--school", "Al Noor", "--grades", "g9", "Grade 10"]
    )
    assert (teacher.command, teacher.grades, teacher.emirate) == (
        "create-teacher",
        ["g9", "Grade 10"],
        None,
    )
    student = parse_args(["create-student", "--email", "s@s.ae", "--school", "X", "--grade", "g9"])
    assert student.grade == "g9"
    assert parse_args(["approve-all"]).role is None
    with pytest.raises(SystemExit):
        parse_args(["create-school", "--name", "X", "--emirate", "Muscat", "--grades", "g9"])
    with pytest.raises(SystemExit):
        parse_args(["approve-all", "--role", "admin"])


def test_cli_reads_grades_as_written_on_the_site() -> None:
    assert grade_ids(["Grade 9", "g9", "KG 1", "pre-kg", "grade_13"]) == [12, 2, 1, 16]
    with pytest.raises(SystemExit, match="Unknown grade"):
        grade_ids(["Grade 14"])
