import re

import pytest
from conftest import WEEK_FORM, csrf, needs_models

from bodymap.db import database as db


def test_public_pages(client):
    assert client.get("/").status_code == 200
    assert client.get("/about").status_code == 200
    assert client.get("/missing").status_code == 404
    assert client.get("/dashboard").status_code == 302


def test_admin_pages_render(client, admin):
    uid = db.create_user("Ana", 29, "female", "lose_fat", "Pass#word1")
    for path in [
        "/dashboard",
        "/settings",
        "/settings/members",
        "/log",
        f"/log?member={uid}",
        "/history",
        f"/history?member={uid}",
        "/account/password",
    ]:
        assert client.get(path).status_code == 200, path


@needs_models
def test_log_week_result_pdf_and_preview(client, admin):
    uid = db.create_user("Ana", 29, "female", "lose_fat", "Pass#word1")
    form = {**WEEK_FORM, "member": uid}
    r = client.post("/api/preview", data=form, headers={"X-CSRF-Token": admin})
    assert r.status_code == 200 and set(r.json["results"]) == {
        "exercise_result",
        "bmi_result",
        "bodyfat_result",
        "calorie_result",
        "fused_result",
    }
    assert db.get_runs_for_user(uid) == []  # preview saves nothing
    r = client.post("/log", data={**form, "csrf_token": admin})
    run_id = int(re.search(r"/result/(\d+)", r.location).group(1))
    assert client.get(f"/result/{run_id}").status_code == 200
    pdf = client.get(f"/result/{run_id}.pdf")
    assert pdf.status_code == 200 and pdf.data.startswith(b"%PDF") and len(pdf.data) > 10_000
    for path in ["/dashboard", f"/history?member={uid}", f"/log?member={uid}"]:
        assert client.get(path).status_code == 200, path


@needs_models
def test_changing_goal_keeps_old_verdicts(client, admin):
    from bodymap.web.services import insights

    uid = db.create_user("Ana", 29, "female", "lose_fat", "Pass#word1")
    client.post(
        "/log", data={**WEEK_FORM, "member": uid, "csrf_token": admin, "week_start": "2026-01-05"}
    )
    run = db.get_runs_for_user(uid)[0]
    before = insights.goal_verdict(run, run["goal"])
    client.post(
        "/settings/profile",
        data={
            "unique_id": uid,
            "name": "Ana",
            "age": "29",
            "gender": "female",
            "body_goal": "gain_muscle",
            "csrf_token": admin,
        },
    )
    run = db.get_run(run["run_id"])
    assert run["goal"] == "lose_fat"  # snapshot untouched
    assert insights.goal_verdict(run, run["goal"]) == before
    page = client.get(f"/result/{run['run_id']}").get_data(as_text=True)
    assert "the goal at the time" in page
    client.post(
        "/log", data={**WEEK_FORM, "member": uid, "csrf_token": admin, "week_start": "2026-01-12"}
    )
    newest = db.get_runs_for_user(uid)[0]
    assert newest["goal"] == "gain_muscle"
    assert [h["goal"] for h in db.get_goal_history(uid)] == ["lose_fat", "gain_muscle"]


@needs_models
def test_member_sees_only_own_report(client, admin):
    a = db.create_user("A", 30, "male", "maintain", "Pass#word1")
    b = db.create_user("B", 30, "male", "maintain", "Pass#word1")
    client.post("/log", data={**WEEK_FORM, "member": b, "csrf_token": admin})
    rid = db.get_runs_for_user(b)[0]["run_id"]
    client.post("/logout", data={"csrf_token": admin})
    admin = csrf(client)
    client.post("/login/user", data={"unique_id": a, "password": "Pass#word1", "csrf_token": admin})
    assert client.get(f"/result/{rid}").status_code == 403
    assert client.get(f"/result/{rid}.pdf").status_code == 403


@pytest.mark.parametrize("bad", [{"bmi_height_cm": ""}, {"tests": []}])
def test_incomplete_week_is_refused(client, admin, bad):
    uid = db.create_user("Ana", 29, "female", "lose_fat", "Pass#word1")
    client.post("/log", data={**WEEK_FORM, **bad, "member": uid, "csrf_token": admin})
    assert db.get_runs_for_user(uid) == []
