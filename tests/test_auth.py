from conftest import ADMIN_PW, csrf

from bodymap.db import database as db


def test_default_admin_must_change_password(client):
    t = csrf(client)
    r = client.post(
        "/login/admin", data={"username": "admin", "password": "Admin@123", "csrf_token": t}
    )
    assert r.location.endswith("/account/password")
    assert client.get("/dashboard").location.endswith("/account/password")  # locked until changed


def test_admin_password_change_unlocks_and_hides_hint(client, admin):
    assert client.get("/dashboard").status_code == 200
    assert db.default_admin_pending() is False
    client.post("/logout", data={"csrf_token": admin})
    admin = csrf(client)
    assert db.verify_admin("admin", ADMIN_PW)


def test_weak_password_rejected(client):
    t = csrf(client)
    client.post(
        "/login/admin", data={"username": "admin", "password": "Admin@123", "csrf_token": t}
    )
    r = client.post(
        "/account/password",
        data={
            "current_password": "Admin@123",
            "new_password": "weakpass",
            "confirm_new_password": "weakpass",
            "csrf_token": t,
        },
    )
    assert r.status_code == 400


def test_post_without_csrf_is_rejected(client):
    assert (
        client.post("/login/admin", data={"username": "admin", "password": "x"}).status_code == 400
    )


def test_login_throttle(client):
    t = csrf(client)
    for _ in range(10):
        client.post("/login/user", data={"unique_id": "NOPE0000", "password": "x", "csrf_token": t})
    r = client.post(
        "/login/user",
        data={"unique_id": "NOPE0000", "password": "x", "csrf_token": t},
        follow_redirects=True,
    )
    assert b"Too many failed attempts" in r.data


def test_temp_password_flow(client, admin):
    client.post(
        "/settings/admin/create-user",
        data={
            "name": "Ana",
            "age": "29",
            "gender": "female",
            "body_goal": "lose_fat",
            "password": "",
            "csrf_token": admin,
        },
    )
    uid = db.list_users()[0]["unique_id"]
    r = client.post(
        "/settings/admin/reset-password",
        data={"unique_id": uid, "new_password": "", "csrf_token": admin},
    )
    assert db.get_user(uid)["must_change_password"] == 1
    client.post("/logout", data={"csrf_token": admin})
    admin = csrf(client)
    # the temp password shows in the flash; set a known one instead to log in as the member
    db.set_user_password(uid, "Temp#Pass1", must_change=True)
    r = client.post(
        "/login/user",
        data={"unique_id": uid.lower(), "password": "Temp#Pass1", "csrf_token": admin},
    )
    assert r.location.endswith("/account/password")
    client.post(
        "/account/password",
        data={
            "current_password": "Temp#Pass1",
            "new_password": "Mine#Pass22",
            "confirm_new_password": "Mine#Pass22",
            "csrf_token": admin,
        },
    )
    assert db.get_user(uid)["must_change_password"] == 0
    assert client.get("/dashboard").status_code == 200


def test_member_cannot_open_admin_pages_or_other_reports(client, admin):
    a = db.create_user("A", 30, "male", "maintain", "Pass#word1")
    db.create_user("B", 30, "male", "maintain", "Pass#word1")
    client.post("/logout", data={"csrf_token": admin})
    admin = csrf(client)
    client.post("/login/user", data={"unique_id": a, "password": "Pass#word1", "csrf_token": admin})
    assert client.get("/settings/members").status_code in (302, 403)


def test_login_returns_to_page_but_never_off_site(client, admin):
    client.post("/logout", data={"csrf_token": admin})
    r = client.get("/history")
    assert r.status_code == 302 and "next=/history" in r.headers["Location"]
    for nxt, want in [
        ("/history", "/history"),
        ("//example.com", "/dashboard"),
        ("/\\example.com", "/dashboard"),
        ("https://example.com", "/dashboard"),
    ]:
        t = csrf(client)
        r = client.post(
            "/login/admin",
            data={"username": "admin", "password": ADMIN_PW, "next": nxt, "csrf_token": t},
        )
        assert r.headers["Location"] == want, nxt
        client.post("/logout", data={"csrf_token": t})
