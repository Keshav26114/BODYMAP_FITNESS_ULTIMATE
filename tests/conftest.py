import re

import pytest

from bodymap import config
from bodymap.web import create_app, security
from bodymap.web.services import inference

ADMIN_PW = "Better#Pass9"


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "test.db"))
    security._FAILED.clear()
    return create_app({"TESTING": True, "SECRET_KEY": "test"})


@pytest.fixture
def client(app):
    return app.test_client()


def csrf(client):
    html = client.get("/").get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


@pytest.fixture
def admin(client):
    """Logged-in admin with the default password already replaced. Returns the CSRF token."""
    t = csrf(client)
    client.post(
        "/login/admin",
        data={"username": "admin", "password": config.DEFAULT_ADMIN_PASSWORD, "csrf_token": t},
    )
    client.post(
        "/account/password",
        data={
            "current_password": config.DEFAULT_ADMIN_PASSWORD,
            "new_password": ADMIN_PW,
            "confirm_new_password": ADMIN_PW,
            "csrf_token": t,
        },
    )
    return t


needs_models = pytest.mark.skipif(
    not inference.models_ready(), reason="models not trained (python -m bodymap.ml.train)"
)

WEEK_FORM = {
    "tests": ["exercise", "bmi", "bodyfat", "calories"],
    "used_inference": "on",
    "ex_squat": "8",
    "ex_bench_press": "6",
    "ex_running": "3",
    "bmi_height_cm": "165",
    "bmi_weight_kg": "70",
    "bf_neck_cm": "33",
    "bf_waist_cm": "80",
    "bf_hip_cm": "100",
    "cal_activity_level": "moderate",
    "cal_current_intake": "1800",
}
