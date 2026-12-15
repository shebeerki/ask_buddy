"""Spec 016: sign-up with school and class, the approval chain, admin user list (AC-1 to AC-7,
AC-26, AC-27)."""

import uuid

import httpx
import pytest
from sqlalchemy import select

from app.cli import approve_all, create_admin, create_member, create_school
from app.db.models import TeacherClass, User, UserRole, UserStatus
from app.db.session import SessionFactory
from tests.integration import support
from tests.integration.fixtures16 import RecordingNotifier
from tests.integration.support import GRADE_9, GRADE_10, KG_1, auth


async def admin(client: httpx.AsyncClient, emails: list[str]) -> dict[str, str]:
    user = await support.signup(client, emails, prefix="admin", role="teacher")
    await support.make_admin(user["email"])
    return user


async def test_signup_validation(client: httpx.AsyncClient, emails: list[str]) -> None:
    """AC-1: role, school and class(es); classes must be the school's; no admin sign-up."""
    other = await support.create_school((GRADE_9,))
    try:
        base = {"email": "x-signup@example.com", "password": "s3cret-pass"}
        emails.append(base["email"])
        as_admin = await client.post(
            "/api/v1/auth/signup", json={**base, **support.profile(), "role": "admin"}
        )
        assert as_admin.status_code == 422
        foreign_class = {
            **support.profile(),
            "class_ids": [str(other.classes[GRADE_9])],
        }
        wrong = await client.post("/api/v1/auth/signup", json={**base, **foreign_class})
        assert wrong.status_code == 422
        assert "classes of the selected school" in wrong.json()["detail"]
        two = await client.post(
            "/api/v1/auth/signup", json={**base, **support.profile(grades=(GRADE_9, GRADE_10))}
        )
        assert two.status_code == 422  # a student has exactly one class
        ok = await client.post("/api/v1/auth/signup", json={**base, **support.profile()})
        assert ok.status_code == 201, ok.text
        user = ok.json()["user"]
        assert (user["role"], user["status"]) == ("student", "pending")
        assert user["class_id"] == str(support.DEFAULT[0].classes[GRADE_9])
    finally:
        await support.drop_school(other)


async def test_teacher_signup_records_all_classes(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    teacher = await support.signup(
        client, emails, prefix="t", approve=False, role="teacher", grades=(GRADE_9, KG_1)
    )
    me = (await client.get("/api/v1/auth/me", headers=auth(teacher))).json()
    assert me["role"] == "teacher"
    assert me["status"] == "pending"
    assert me["class_id"] is None
    assert {c["grade_name"] for c in me["teacher_classes"]} == {"Grade 9", "KG 1"}
    assert me["school"]["name"] == support.DEFAULT[0].name


async def test_pending_and_rejected_are_403(client: httpx.AsyncClient, emails: list[str]) -> None:
    """AC-2: they can sign in and read /auth/me, and nothing else."""
    user = await support.signup(client, emails, approve=False)
    me = await client.get("/api/v1/auth/me", headers=auth(user))
    assert me.status_code == 200
    assert me.json()["status"] == "pending"
    for path in ("/api/v1/documents", "/api/v1/chat/sessions", "/api/v1/usage"):
        response = await client.get(path, headers=auth(user))
        assert response.status_code == 403, path
        assert response.json()["detail"] == "Your account is waiting for approval."
    login = await client.post(
        "/api/v1/auth/login", json={"email": user["email"], "password": "s3cret-pass"}
    )
    assert login.status_code == 200

    await support.set_status(user["email"], UserStatus.rejected)
    rejected = await client.get("/api/v1/documents", headers=auth(user))
    assert rejected.status_code == 403
    assert rejected.json()["detail"] == "Your account was not approved."


async def test_admin_approves_teacher(
    client: httpx.AsyncClient, emails: list[str], notifier: RecordingNotifier
) -> None:
    """AC-3 and AC-5: admins hear about a new teacher, then decide."""
    boss = await admin(client, emails)
    teacher = await support.signup(client, emails, prefix="t", approve=False, role="teacher")
    pending = notifier.to(boss["id"], "account.pending")
    assert any(e["email"] == teacher["email"] and e["role"] == "teacher" for e in pending)

    queue = await client.get(
        "/api/v1/admin/users",
        params={"role": "teacher", "status": "pending", "school_id": str(support.DEFAULT[0].id)},
        headers=auth(boss),
    )
    assert teacher["email"] in [u["email"] for u in queue.json()["items"]]

    decided = await client.post(
        f"/api/v1/admin/users/{teacher['id']}/decision",
        json={"decision": "approve", "note": "Welcome"},
        headers=auth(boss),
    )
    assert decided.status_code == 200, decided.text
    assert decided.json()["status"] == "approved"
    assert decided.json()["teacher_classes"] == [f"Grade 9 · {support.DEFAULT[0].name}"]
    # Applies on the next request: no new token needed.
    assert (await client.get("/api/v1/documents", headers=auth(teacher))).status_code == 200

    other = await support.signup(client, emails, prefix="t", approve=False, role="teacher")
    no = await client.post(
        f"/api/v1/admin/users/{other['id']}/decision",
        json={"decision": "reject", "note": "Not on staff list"},
        headers=auth(boss),
    )
    assert no.json()["status"] == "rejected"
    me = (await client.get("/api/v1/auth/me", headers=auth(other))).json()
    assert me["review_note"] == "Not on staff list"


async def test_teacher_approves_own_class_only(
    client: httpx.AsyncClient, emails: list[str], notifier: RecordingNotifier
) -> None:
    """AC-4 and AC-5: the class's teacher hears about and decides its students only."""
    school = support.DEFAULT[0]
    teacher = await support.signup(client, emails, prefix="t", role="teacher", grades=(GRADE_9,))
    student = await support.signup(client, emails, prefix="s", approve=False)
    other_class = await support.signup(
        client, emails, prefix="s", approve=False, grades=(GRADE_10,)
    )
    assert notifier.to(teacher["id"], "account.pending")[-1]["email"] == student["email"]

    grade9, grade10 = school.classes[GRADE_9], school.classes[GRADE_10]
    listed = await client.get(
        f"/api/v1/classes/{grade9}/students", params={"status": "pending"}, headers=auth(teacher)
    )
    assert student["email"] in [s["email"] for s in listed.json()["items"]]
    assert (
        await client.get(f"/api/v1/classes/{grade10}/students", headers=auth(teacher))
    ).status_code == 404

    wrong = await client.post(
        f"/api/v1/classes/{grade9}/students/{other_class['id']}/decision",
        json={"decision": "approve"},
        headers=auth(teacher),
    )
    assert wrong.status_code == 404
    via_admin_route = await client.post(
        f"/api/v1/admin/users/{student['id']}/decision",
        json={"decision": "approve"},
        headers=auth(teacher),
    )
    assert via_admin_route.status_code == 403  # AC-26

    ok = await client.post(
        f"/api/v1/classes/{grade9}/students/{student['id']}/decision",
        json={"decision": "approve"},
        headers=auth(teacher),
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved"
    assert (await client.get("/api/v1/documents", headers=auth(student))).status_code == 200


async def test_student_of_class_without_teacher_goes_to_admins(
    client: httpx.AsyncClient, emails: list[str], notifier: RecordingNotifier
) -> None:
    boss = await admin(client, emails)
    student = await support.signup(client, emails, prefix="s", approve=False, grades=(KG_1,))
    assert any(e["email"] == student["email"] for e in notifier.to(boss["id"], "account.pending"))
    ok = await client.post(
        f"/api/v1/admin/users/{student['id']}/decision",
        json={"decision": "approve"},
        headers=auth(boss),
    )
    assert ok.json()["status"] == "approved"


async def test_students_cannot_use_teacher_or_admin_routes(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    student = await support.signup(client, emails, prefix="s")
    grade9 = support.DEFAULT[0].classes[GRADE_9]
    assert (await client.get("/api/v1/classes/mine", headers=auth(student))).status_code == 403
    assert (
        await client.get(f"/api/v1/classes/{grade9}/batches", headers=auth(student))
    ).status_code == 403
    assert (await client.get("/api/v1/admin/users", headers=auth(student))).status_code == 403
    assert (await client.get("/api/v1/admin/resources", headers=auth(student))).status_code == 403


async def test_admin_lists_users_filtered_paged(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """AC-27: filters, cursor pages with no repeats, and the total."""
    boss = await admin(client, emails)
    made = [
        (await support.signup(client, emails, prefix="page", approve=False))["email"]
        for _ in range(5)
    ]
    params: dict[str, str | int] = {
        "role": "student",
        "status": "pending",
        "q": "page-",
        "limit": 2,
    }
    seen: list[str] = []
    cursor = None
    while True:
        page = await client.get(
            "/api/v1/admin/users",
            params={**params, "cursor": cursor} if cursor else params,
            headers=auth(boss),
        )
        assert page.status_code == 200, page.text
        body = page.json()
        assert body["total"] >= 5
        seen += [u["email"] for u in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert set(made) <= set(seen)
    assert len(seen) == len(set(seen))  # no repeats
    other_filter = await client.get(
        "/api/v1/admin/users",
        params={"status": "approved", "cursor": cursor or "x"},
        headers=auth(boss),
    )
    assert other_filter.status_code == 400


async def test_google_style_incomplete_account_completes_profile(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """AC-7: an incomplete account chooses role, school and class, then waits."""
    user = await support.signup(client, emails, approve=False)
    await support.set_status(user["email"], UserStatus.incomplete)
    blocked = await client.get("/api/v1/documents", headers=auth(user))
    assert blocked.json()["detail"] == "Finish setting up your account first."
    done = await client.post(
        "/api/v1/auth/complete-profile",
        json=support.profile(role="teacher", grades=(GRADE_10,)),
        headers=auth(user),
    )
    assert done.status_code == 200, done.text
    assert (done.json()["role"], done.json()["status"]) == ("teacher", "pending")
    again = await client.post(
        "/api/v1/auth/complete-profile", json=support.profile(), headers=auth(user)
    )
    assert again.status_code == 409


async def test_create_admin_cli(emails: list[str]) -> None:
    """AC-6: the CLI makes or promotes an admin outside the API."""
    email = "cli-admin@example.com"
    emails.append(email)
    user, created = await create_admin(email, "Site Admin", "a-long-password-123")
    assert created
    assert user.role == "admin"
    assert user.status == "approved"
    again, created_again = await create_admin(email, None, None)
    assert not created_again
    assert again.id == user.id
    async with SessionFactory() as session:
        stored = (await session.execute(select(User).where(User.email == email))).scalar_one()
        assert stored.full_name == "Site Admin"
        assert stored.hashed_password  # kept


async def test_admin_assigns_teacher_to_any_class(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """AC-12: any class, any school; idempotent; removable."""
    boss = await admin(client, emails)
    teacher = await support.signup(client, emails, prefix="t", role="teacher")
    other = await support.create_school((GRADE_10,))
    try:
        target = other.classes[GRADE_10]
        path = f"/api/v1/admin/teachers/{teacher['id']}/classes/{target}"
        assert (await client.put(path, headers=auth(boss))).status_code == 204
        assert (await client.put(path, headers=auth(boss))).status_code == 204
        mine = (await client.get("/api/v1/classes/mine", headers=auth(teacher))).json()
        assert str(target) in [c["id"] for c in mine]
        assert (await client.delete(path, headers=auth(boss))).status_code == 204
        async with SessionFactory() as session:
            rows = await session.execute(
                select(TeacherClass).where(TeacherClass.class_id == target)
            )
            assert rows.first() is None
    finally:
        await support.drop_school(other)


async def test_cli_creates_school_teacher_and_student(
    client: httpx.AsyncClient, emails: list[str]
) -> None:
    """The CLI makes a school with its classes, then approved teachers and students in it."""
    boss = "cli-boss@example.com"
    teacher_email, student_email = "cli-teacher@example.com", "cli-student@example.com"
    emails.extend([boss, teacher_email, student_email])
    await create_admin(boss, "Boss", "a-long-password-123")
    name = f"CLI School {uuid.uuid4().hex[:8]}"
    school = await create_school(name, "Sharjah", ["Grade 9", "g10", "Grade 9"], "British")
    made = support.TestSchool(school.id, name, {c.grade_level_id: c.id for c in school.classes})
    try:
        assert set(made.classes) == {GRADE_9, GRADE_10}
        with pytest.raises(SystemExit, match="already exists"):
            await create_school(name.upper(), "Sharjah", ["g9"])

        teacher = await create_member(
            UserRole.teacher, teacher_email, "Ms T", "teacher-pass", name.lower(), ["g9", "g10"]
        )
        student = await create_member(
            UserRole.student, student_email, "S", "student-pass", str(school.id), ["Grade 9"]
        )
        assert (teacher.status, student.status) == ("approved", "approved")
        assert student.class_id == made.classes[GRADE_9]
        logged_in = await client.post(
            "/api/v1/auth/login", json={"email": teacher_email, "password": "teacher-pass"}
        )
        assert logged_in.status_code == 200, logged_in.text
        mine = await client.get(
            "/api/v1/classes/mine",
            headers={"Authorization": f"Bearer {logged_in.json()['access_token']}"},
        )
        assert {c["id"] for c in mine.json()} == {str(i) for i in made.classes.values()}

        with pytest.raises(SystemExit, match="already exists"):
            await create_member(UserRole.student, student_email, None, "x" * 8, name, ["g9"])
        with pytest.raises(SystemExit, match="no class for Grade 11"):
            await create_member(UserRole.teacher, "x@example.com", None, "x" * 8, name, ["g11"])
        with pytest.raises(SystemExit, match="No school"):
            await create_member(UserRole.teacher, "x@example.com", None, "x" * 8, "Nowhere", ["g9"])

        await support.set_status(student_email, UserStatus.pending)
        approved = await approve_all(UserRole.student.value)
        assert student_email in [u.email for u in approved]
        assert teacher_email not in [u.email for u in approved]
    finally:
        await support.drop_school(made)
