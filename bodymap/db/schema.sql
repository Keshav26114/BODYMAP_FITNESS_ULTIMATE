-- Bodymap Fitness Ultimate schema. Created on first connection; columns
-- added in later versions are patched in by database._add_missing_columns.

CREATE TABLE IF NOT EXISTS users (
    unique_id            TEXT PRIMARY KEY,           -- 8-char member ID
    name                 TEXT NOT NULL,
    age                  INTEGER NOT NULL,
    gender               TEXT NOT NULL,              -- male | female | other
    body_goal            TEXT NOT NULL,              -- current goal
    password_hash        TEXT,
    must_change_password INTEGER NOT NULL DEFAULT 0, -- 1 after an admin reset
    created_at           TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS admins (
    admin_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    username             TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash        TEXT NOT NULL,
    must_change_password INTEGER NOT NULL DEFAULT 0, -- 1 for the default admin
    created_at           TEXT NOT NULL
);

-- Site-wide default look (admins change it); members can override it.
CREATE TABLE IF NOT EXISTS app_settings (
    id         INTEGER PRIMARY KEY CHECK (id = 1),
    mode       TEXT NOT NULL DEFAULT 'system',  -- light | dark | system
    palette    TEXT NOT NULL DEFAULT 'ember',
    font_size  TEXT NOT NULL DEFAULT 'medium'
);

-- Every goal a member has had, so old results keep the goal they were judged against.
CREATE TABLE IF NOT EXISTS goal_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    unique_id  TEXT NOT NULL REFERENCES users(unique_id) ON DELETE CASCADE,
    goal       TEXT NOT NULL,
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS test_runs (
    run_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    unique_id            TEXT NOT NULL REFERENCES users(unique_id) ON DELETE CASCADE,
    run_at               TEXT NOT NULL,
    goal                 TEXT,             -- goal at the time of this run (snapshot)
    tests_included       TEXT NOT NULL,    -- e.g. "exercise,bmi"
    used_inference       INTEGER NOT NULL,
    week_start           TEXT,             -- Monday, YYYY-MM-DD
    week_end             TEXT,             -- Sunday
    exercise_inputs_json TEXT,
    bmi_height_cm        REAL,
    bmi_weight_kg        REAL,
    bf_neck_cm           REAL,
    bf_waist_cm          REAL,
    bf_hip_cm            REAL,
    cal_activity_level   TEXT,
    cal_current_intake   REAL,
    exercise_result_json TEXT,
    bmi_result_json      TEXT,
    bodyfat_result_json  TEXT,
    calorie_result_json  TEXT,
    fused_result_json    TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_user_week ON test_runs(unique_id, week_start);

-- One row per day a member logged anything (day streak in the header).
CREATE TABLE IF NOT EXISTS streaks (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    unique_id  TEXT NOT NULL REFERENCES users(unique_id) ON DELETE CASCADE,
    date       TEXT NOT NULL,
    checked_in INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_streaks_user_date ON streaks(unique_id, date);

-- Per-member look + last values used to pre-fill the form.
CREATE TABLE IF NOT EXISTS user_preferences (
    unique_id               TEXT PRIMARY KEY REFERENCES users(unique_id) ON DELETE CASCADE,
    mode                    TEXT,          -- NULL = follow site default
    palette                 TEXT,
    font_size               TEXT,
    reduce_motion           INTEGER NOT NULL DEFAULT 0,
    avg_height_cm           REAL,
    avg_weight_kg           REAL,
    avg_neck_cm             REAL,
    avg_waist_cm            REAL,
    avg_hip_cm              REAL,
    avg_activity_level      TEXT,
    avg_current_intake      REAL,
    avg_exercise_sets_total REAL,
    updated_at              TEXT NOT NULL
);
