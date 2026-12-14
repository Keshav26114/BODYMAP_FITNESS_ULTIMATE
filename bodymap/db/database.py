"""
bodymap/db/database.py: thin sqlite3 data-access layer (no ORM).

JSON columns are encoded on write and decoded on read, so callers only see
plain dicts. The schema, migrations and seed rows run once per process.
"""

import json
import os
import secrets
import sqlite3
import string
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from werkzeug.security import check_password_hash, generate_password_hash

from bodymap import config

_JSON_COLUMNS = (
    "exercise_inputs_json",
    "exercise_result_json",
    "bmi_result_json",
    "bodyfat_result_json",
    "calorie_result_json",
    "fused_result_json",
)
_RUN_COLUMNS = (
    "goal",
    "tests_included",
    "used_inference",
    "week_start",
    "week_end",
    "bmi_height_cm",
    "bmi_weight_kg",
    "bf_neck_cm",
    "bf_waist_cm",
    "bf_hip_cm",
    "cal_activity_level",
    "cal_current_intake",
) + _JSON_COLUMNS
_PREF_FIELDS = (
    "mode",
    "palette",
    "font_size",
    "reduce_motion",
    "avg_height_cm",
    "avg_weight_kg",
    "avg_neck_cm",
    "avg_waist_cm",
    "avg_hip_cm",
    "avg_activity_level",
    "avg_current_intake",
    "avg_exercise_sets_total",
)
# Columns newer than the first release; patched into older databases.
_LATER_COLUMNS = {
    "users": {"must_change_password": "INTEGER NOT NULL DEFAULT 0"},
    "admins": {"must_change_password": "INTEGER NOT NULL DEFAULT 0"},
    "test_runs": {"goal": "TEXT", "week_start": "TEXT", "week_end": "TEXT"},
    "user_preferences": {
        "mode": "TEXT",
        "palette": "TEXT",
        "font_size": "TEXT",
        "reduce_motion": "INTEGER NOT NULL DEFAULT 0",
    },
}

_INITIALIZED_PATH = None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect():
    global _INITIALIZED_PATH
    os.makedirs(os.path.dirname(config.DB_PATH) or ".", exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if _INITIALIZED_PATH != config.DB_PATH:
        with open(config.SCHEMA_PATH, encoding="utf-8") as f:
            conn.executescript(f.read())
        _add_missing_columns(conn)
        _ensure_default_admin(conn)
        conn.execute("INSERT OR IGNORE INTO app_settings (id) VALUES (1)")
        conn.commit()
        _INITIALIZED_PATH = config.DB_PATH
    return conn


@contextmanager
def db():
    conn = _connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _add_missing_columns(conn):
    for table, cols in _LATER_COLUMNS.items():
        have = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, decl in cols.items():
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def _ensure_default_admin(conn):
    """First run: create the basic admin account. It must pick a new password
    at first login, so the well-known default only works once."""
    if conn.execute("SELECT 1 FROM admins LIMIT 1").fetchone():
        return
    conn.execute(
        "INSERT INTO admins (username, password_hash, must_change_password, created_at) "
        "VALUES (?, ?, 1, ?)",
        (
            config.DEFAULT_ADMIN_USERNAME,
            generate_password_hash(config.DEFAULT_ADMIN_PASSWORD),
            _now(),
        ),
    )
    print(
        f"[bodymap] Created default admin '{config.DEFAULT_ADMIN_USERNAME}' / "
        f"'{config.DEFAULT_ADMIN_PASSWORD}'. You'll be asked to change it at first login.",
        flush=True,
    )


def _one(sql, args=()):
    with db() as conn:
        row = conn.execute(sql, args).fetchone()
        return dict(row) if row else None


def _all(sql, args=()):
    with db() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def _exec(sql, args=()):
    with db() as conn:
        return conn.execute(sql, args).rowcount


# ---------------------------------------------------------------------------
# USERS
# ---------------------------------------------------------------------------
def generate_unique_id():
    alphabet = string.ascii_uppercase + string.digits
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(8))
        if not _one("SELECT 1 AS x FROM users WHERE unique_id = ?", (code,)):
            return code


def create_user(name, age, gender, body_goal, password, must_change=False):
    uid = generate_unique_id()
    now = _now()
    with db() as conn:
        conn.execute(
            "INSERT INTO users (unique_id, name, age, gender, body_goal, password_hash, "
            "must_change_password, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                uid,
                name,
                int(age),
                gender,
                body_goal,
                generate_password_hash(password),
                int(must_change),
                now,
            ),
        )
        conn.execute(
            "INSERT INTO goal_history (unique_id, goal, changed_at) VALUES (?, ?, ?)",
            (uid, body_goal, now),
        )
    return uid


def get_user(unique_id):
    return _one("SELECT * FROM users WHERE unique_id = ?", ((unique_id or "").upper(),))


def verify_user(unique_id, password):
    user = get_user(unique_id)
    if (
        user
        and user.get("password_hash")
        and check_password_hash(user["password_hash"], password or "")
    ):
        return user
    return None


def list_users():
    return _all("SELECT unique_id, name FROM users ORDER BY name COLLATE NOCASE")


def list_users_full():
    return _all(
        "SELECT u.unique_id, u.name, u.age, u.gender, u.body_goal, u.created_at, "
        "u.must_change_password, COUNT(t.run_id) AS run_count, MAX(t.week_start) AS last_week "
        "FROM users u LEFT JOIN test_runs t ON t.unique_id = u.unique_id "
        "GROUP BY u.unique_id ORDER BY u.name COLLATE NOCASE"
    )


def update_profile(unique_id, name=None, age=None, gender=None, body_goal=None):
    """Update any subset of profile fields. A goal change is logged to
    goal_history; existing results keep the goal stored on each run."""
    user = get_user(unique_id)
    if not user:
        return False
    fields = {
        k: v
        for k, v in (("name", name), ("age", age), ("gender", gender), ("body_goal", body_goal))
        if v not in (None, "")
    }
    if not fields:
        return True
    with db() as conn:
        conn.execute(
            f"UPDATE users SET {', '.join(f'{k} = ?' for k in fields)} WHERE unique_id = ?",
            (*fields.values(), user["unique_id"]),
        )
        if body_goal and body_goal != user["body_goal"]:
            conn.execute(
                "INSERT INTO goal_history (unique_id, goal, changed_at) VALUES (?, ?, ?)",
                (user["unique_id"], body_goal, _now()),
            )
    return True


def get_goal_history(unique_id):
    return _all(
        "SELECT goal, changed_at FROM goal_history WHERE unique_id = ? ORDER BY id", (unique_id,)
    )


def set_user_password(unique_id, new_password, must_change=False):
    return (
        _exec(
            "UPDATE users SET password_hash = ?, must_change_password = ? WHERE unique_id = ?",
            (generate_password_hash(new_password), int(must_change), unique_id),
        )
        > 0
    )


def delete_user(unique_id):
    with db() as conn:
        for table in ("test_runs", "streaks", "user_preferences", "goal_history"):
            conn.execute(f"DELETE FROM {table} WHERE unique_id = ?", (unique_id,))
        return conn.execute("DELETE FROM users WHERE unique_id = ?", (unique_id,)).rowcount > 0


# ---------------------------------------------------------------------------
# ADMINS
# ---------------------------------------------------------------------------
def create_admin(username, password, must_change=False):
    try:
        _exec(
            "INSERT INTO admins (username, password_hash, must_change_password, created_at) "
            "VALUES (?, ?, ?, ?)",
            (username, generate_password_hash(password), int(must_change), _now()),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def get_admin(username):
    return _one("SELECT * FROM admins WHERE username = ?", (username,))


def verify_admin(username, password):
    admin = get_admin(username or "")
    if admin and check_password_hash(admin["password_hash"], password or ""):
        return admin
    return None


def set_admin_password(username, new_password, must_change=False):
    return (
        _exec(
            "UPDATE admins SET password_hash = ?, must_change_password = ? WHERE username = ?",
            (generate_password_hash(new_password), int(must_change), username),
        )
        > 0
    )


def default_admin_pending():
    """True while the seeded admin still has its well-known first-run password."""
    row = _one(
        "SELECT must_change_password FROM admins WHERE username = ?",
        (config.DEFAULT_ADMIN_USERNAME,),
    )
    return bool(
        row and row["must_change_password"] and config.DEFAULT_ADMIN_PASSWORD == "Admin@123"
    )


def list_admins():
    return _all("SELECT username, created_at, must_change_password FROM admins ORDER BY username")


# ---------------------------------------------------------------------------
# APPEARANCE: site default + per-member overrides
# ---------------------------------------------------------------------------
def get_appearance():
    return _one("SELECT mode, palette, font_size FROM app_settings WHERE id = 1") or {
        "mode": "system",
        "palette": "ember",
        "font_size": "medium",
    }


def update_appearance(mode, palette, font_size):
    _exec(
        "UPDATE app_settings SET mode = ?, palette = ?, font_size = ? WHERE id = 1",
        (mode, palette, font_size),
    )


def get_preferences(unique_id):
    return _one("SELECT * FROM user_preferences WHERE unique_id = ?", (unique_id,))


def update_preferences(unique_id, **values):
    """Set any of _PREF_FIELDS. A value of None leaves that field unchanged;
    pass clear=[...] to reset fields to NULL (e.g. back to the site theme)."""
    clear = values.pop("clear", ())
    bad = set(values) - set(_PREF_FIELDS) | set(clear) - set(_PREF_FIELDS)
    if bad:
        raise ValueError(f"unknown preference fields: {bad}")
    values = {k: v for k, v in values.items() if v is not None}
    values.update({k: None for k in clear})
    with db() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO user_preferences (unique_id, updated_at) VALUES (?, ?)",
            (unique_id, _now()),
        )
        if values:
            conn.execute(
                f"UPDATE user_preferences SET {', '.join(f'{k} = ?' for k in values)}, updated_at = ? "
                "WHERE unique_id = ?",
                (*values.values(), _now(), unique_id),
            )


# ---------------------------------------------------------------------------
# TEST RUNS
# ---------------------------------------------------------------------------
def insert_test_run(unique_id, **fields):
    bad = set(fields) - set(_RUN_COLUMNS)
    if bad:
        raise ValueError(f"unknown run fields: {bad}")
    for col in _JSON_COLUMNS:
        if fields.get(col) is not None:
            fields[col] = json.dumps(fields[col])
    fields["used_inference"] = int(bool(fields.get("used_inference")))
    cols = ["unique_id", "run_at"] + list(fields)
    with db() as conn:
        cur = conn.execute(
            f"INSERT INTO test_runs ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            (unique_id, _now(), *fields.values()),
        )
        return cur.lastrowid


def _decode(row):
    if row is None:
        return None
    for col in _JSON_COLUMNS:
        if row.get(col):
            row[col] = json.loads(row[col])
    return row


def get_run(run_id):
    return _decode(_one("SELECT * FROM test_runs WHERE run_id = ?", (run_id,)))


def get_runs_for_user(unique_id):
    return [
        _decode(r)
        for r in _all(
            "SELECT * FROM test_runs WHERE unique_id = ? ORDER BY week_start DESC, run_id DESC",
            (unique_id,),
        )
    ]


def get_weeks_for_user(unique_id):
    """Latest run per logged week, most recent week first."""
    return [
        _decode(r)
        for r in _all(
            "SELECT t.* FROM test_runs t JOIN (SELECT week_start, MAX(run_id) AS rid FROM test_runs "
            "WHERE unique_id = ? AND week_start IS NOT NULL GROUP BY week_start) w ON t.run_id = w.rid "
            "ORDER BY t.week_start DESC",
            (unique_id,),
        )
    ]


def get_previous_run(unique_id, week_start):
    """The latest run from an earlier week than `week_start` (for week-over-week trends)."""
    return (
        _decode(
            _one(
                "SELECT * FROM test_runs WHERE unique_id = ? AND week_start < ? "
                "ORDER BY week_start DESC, run_id DESC LIMIT 1",
                (unique_id, week_start or ""),
            )
        )
        if week_start
        else None
    )


# ---------------------------------------------------------------------------
# DAY STREAK (header badge)
# ---------------------------------------------------------------------------
def checkin_streak(unique_id, date_iso=None):
    _exec(
        "INSERT OR REPLACE INTO streaks (unique_id, date, checked_in, created_at) VALUES (?, ?, 1, ?)",
        (unique_id, date_iso or date.today().isoformat(), _now()),
    )


def get_current_streak(unique_id):
    days = []
    for r in _all("SELECT date FROM streaks WHERE unique_id = ? ORDER BY date DESC", (unique_id,)):
        try:
            days.append(date.fromisoformat(r["date"]))
        except ValueError:
            continue
    if not days:
        return {"current": 0, "best": 0}
    current, check = 0, date.today()
    if days[0] == check - timedelta(days=1):
        check = days[0]  # yesterday still counts as "current"
    for d in days:
        if d == check:
            current += 1
            check -= timedelta(days=1)
        elif d < check:
            break
    best = run = 1
    for a, b in zip(days, days[1:]):
        run = run + 1 if (a - b).days == 1 else 1
        best = max(best, run)
    return {"current": current, "best": best}


if __name__ == "__main__":
    _connect().close()
    print(f"Database ready at {config.DB_PATH}")
