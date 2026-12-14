"""
bodymap/config.py: the single source of truth for paths, catalogs,
vocabularies, hyperparameters and input bounds.

Nothing else hard-codes an exercise name, threshold, path or hyperparameter.
The judgement rules (bands, targets, "is this good for my goal?") live in
bodymap/rules.py; the neural-network feature layout lives in
bodymap/features.py.
"""

import math
import os
import re
import secrets

# ---------------------------------------------------------------------------
# PATHS  (generated artifacts live outside the package and are git-ignored)
# ---------------------------------------------------------------------------
PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(PACKAGE_DIR)
ARTIFACT_DIR = os.environ.get("BODYMAP_ARTIFACT_DIR", os.path.join(ROOT_DIR, "artifacts"))

RAW_DIR = os.path.join(ARTIFACT_DIR, "data", "raw")
PROCESSED_DIR = os.path.join(ARTIFACT_DIR, "data", "processed")
RAW_LOGS_PATH = os.path.join(RAW_DIR, "weekly_logs.csv")
IMPUTE_STATS_PATH = os.path.join(PROCESSED_DIR, "impute_stats.json")
CHECKPOINT_DIR = os.path.join(ARTIFACT_DIR, "checkpoints")
METRICS_PATH = os.path.join(CHECKPOINT_DIR, "metrics.json")
CHECKPOINTS = {
    "exercise": os.path.join(CHECKPOINT_DIR, "exercise_branch.pt"),
    "bmi": os.path.join(CHECKPOINT_DIR, "bmi_branch.pt"),
    "bodyfat": os.path.join(CHECKPOINT_DIR, "bodyfat_branch.pt"),
    "calories": os.path.join(CHECKPOINT_DIR, "calorie_branch.pt"),
    "fusion": os.path.join(CHECKPOINT_DIR, "fusion_model.pt"),
}

DB_PATH = os.environ.get("BODYMAP_DB_PATH", os.path.join(ARTIFACT_DIR, "bodymap.db"))
SCHEMA_PATH = os.path.join(PACKAGE_DIR, "db", "schema.sql")

# Session signing key. Set BODYMAP_SECRET_KEY in any real deployment, or
# everyone is logged out whenever the server restarts.
SECRET_KEY = os.environ.get("BODYMAP_SECRET_KEY") or secrets.token_hex(32)

# Default admin, created the first time the database is opened. It must
# change its password at first login (see db.database._ensure_default_admin).
DEFAULT_ADMIN_USERNAME = os.environ.get("BODYMAP_ADMIN_USERNAME", "admin")
DEFAULT_ADMIN_PASSWORD = os.environ.get("BODYMAP_ADMIN_PASSWORD", "Admin@123")

# ---------------------------------------------------------------------------
# EXERCISE CATALOG: 44 exercises in 9 groups.
# baseline = a healthy weekly amount for that exercise. Resistance groups sum
# to 15-24 sets/week (Schoenfeld et al. 2017 dose-response: 10+ weekly sets
# per muscle; 12-20 suggested for trained lifters). Cardio counts sessions.
# ---------------------------------------------------------------------------
_CATALOG = {
    "Shoulder": [
        ("overhead_press", "Overhead Press", 3),
        ("lateral_raise", "Lateral Raise", 4),
        ("rear_delt_fly", "Rear Delt Fly", 4),
        ("arnold_press", "Arnold Press", 3),
        ("front_raise", "Front Raise", 4),
    ],
    "Chest": [
        ("bench_press", "Bench Press", 4),
        ("incline_db_press", "Incline Dumbbell Press", 4),
        ("chest_fly", "Chest Fly", 4),
        ("pushups", "Push-Ups", 6),
        ("cable_crossover", "Cable Crossover", 4),
    ],
    "Triceps": [
        ("tricep_pushdown", "Tricep Pushdown", 3),
        ("skull_crushers", "Skull Crushers", 3),
        ("overhead_tricep_ext", "Overhead Tricep Extension", 3),
        ("close_grip_bench", "Close-Grip Bench Press", 3),
        ("dips", "Dips", 3),
    ],
    "Biceps": [
        ("barbell_curl", "Barbell Curl", 3),
        ("hammer_curl", "Hammer Curl", 3),
        ("concentration_curl", "Concentration Curl", 3),
        ("preacher_curl", "Preacher Curl", 3),
        ("cable_curl", "Cable Curl", 3),
    ],
    "Abs": [
        ("crunches", "Crunches", 3),
        ("plank", "Plank", 10),
        ("hanging_leg_raise", "Hanging Leg Raise", 2),
        ("cable_crunch", "Cable Crunch", 2),
        ("russian_twist", "Russian Twist", 3),
    ],
    "Quads": [
        ("squat", "Squat", 5),
        ("leg_press", "Leg Press", 7),
        ("leg_extension", "Leg Extension", 5),
        ("walking_lunges", "Walking Lunges", 4),
        ("bulgarian_split_squat", "Bulgarian Split Squat", 3),
    ],
    "Hamstrings": [
        ("leg_curl", "Leg Curl", 5),
        ("romanian_deadlift", "Romanian Deadlift", 3),
        ("good_morning", "Good Morning", 3),
        ("glute_ham_raise", "Glute Ham Raise", 2),
        ("stiff_leg_deadlift", "Stiff-Leg Deadlift", 3),
    ],
    "Calves": [
        ("standing_calf_raise", "Standing Calf Raise", 6),
        ("seated_calf_raise", "Seated Calf Raise", 5),
        ("leg_press_calf_push", "Leg Press Calf Push", 4),
        ("jump_rope", "Jump Rope", 1),
    ],
    "Cardio": [
        ("running", "Running", 1),
        ("cycling", "Cycling", 1),
        ("rowing_machine", "Rowing Machine", 1),
        ("stair_climber", "Stair Climber", 1),
        ("swimming", "Swimming", 1),
    ],
}
EXERCISES = [
    {"id": i, "name": n, "group": g, "unit": "sessions" if g == "Cardio" else "sets", "baseline": b}
    for g, items in _CATALOG.items()
    for i, n, b in items
]
EXERCISE_IDS = [e["id"] for e in EXERCISES]  # fixes the network input layout
EXERCISE_GROUPS = list(_CATALOG)
RESISTANCE_GROUPS = [g for g in EXERCISE_GROUPS if g != "Cardio"]
EXERCISE_BY_ID = {e["id"]: e for e in EXERCISES}
EXERCISE_GROUP_BASELINES = {g: sum(b for _, _, b in items) for g, items in _CATALOG.items()}

# ---------------------------------------------------------------------------
# LABEL VOCABULARIES
# ---------------------------------------------------------------------------
TRAINING_ADEQUACY = {0: "Under-training", 1: "Balanced", 2: "Over-training"}
BMI_BANDS = {0: "Underweight", 1: "Normal", 2: "Overweight", 3: "Obese"}
BODYFAT_BANDS = {0: "Essential", 1: "Athletic", 2: "Fitness", 3: "Average", 4: "Obese"}
CALORIE_BANDS = {0: "Under-eating", 1: "On-target", 2: "Over-eating"}
ARCHETYPES = {
    0: "Obesity Risk",
    1: "Buff / Muscular",
    2: "Skinny Athlete",
    3: "Average / Balanced",
    4: "Endurance-Focused",
}
ALIGNMENT_BANDS = {0: "Off track", 1: "Mixed", 2: "On track"}
BODY_GOALS = {0: "lose_fat", 1: "gain_muscle", 2: "maintain", 3: "improve_endurance"}
GOAL_IDS = {v: k for k, v in BODY_GOALS.items()}
GOAL_LABELS = {
    "lose_fat": "Lose fat",
    "gain_muscle": "Gain muscle",
    "maintain": "Maintain",
    "improve_endurance": "Improve endurance",
}
ACTIVITY_LEVELS = {0: "sedentary", 1: "light", 2: "moderate", 3: "active", 4: "very_active"}
ACTIVITY_IDS = {v: k for k, v in ACTIVITY_LEVELS.items()}
ACTIVITY_MULTIPLIERS = {0: 1.2, 1: 1.375, 2: 1.55, 3: 1.725, 4: 1.9}

# Calorie target = maintenance (Mifflin-St Jeor x activity) x goal factor.
# A ~20% deficit for fat loss and a ~10% surplus for a lean bulk are the
# usual coaching defaults; endurance training adds a small fuelling margin.
GOAL_CALORIE_FACTOR = {
    "lose_fat": 0.80,
    "gain_muscle": 1.10,
    "maintain": 1.00,
    "improve_endurance": 1.05,
}

BMI_CUTOFFS = [18.5, 25, 30]  # WHO adult bands
BODYFAT_CUTOFFS = {
    "male": [6, 14, 18, 25],  # ACE categories
    "female": [14, 21, 25, 32],
}

BRANCHES = ["exercise", "bmi", "bodyfat", "calories"]
TEST_LABELS = {"exercise": "Exercise", "bmi": "BMI", "bodyfat": "Body fat", "calories": "Calories"}

# ---------------------------------------------------------------------------
# MODEL + TRAINING HYPERPARAMETERS
# ---------------------------------------------------------------------------
EMBED_DIM = 32
HIDDEN_DIM = 64
NUM_ATTENTION_HEADS = 4
FUSION_LAYERS = 2
LEARNING_RATE = 2e-3
WEIGHT_DECAY = 1e-4
LABEL_SMOOTHING = 0.05
BATCH_SIZE = 256
MAX_EPOCHS = 60
EARLY_STOPPING_PATIENCE = 10
MODALITY_KEEP_PROB = 0.6
RANDOM_SEED = 42

# Dataset size (python -m bodymap.data.generator --users N overrides it).
NUM_SYNTHETIC_USERS = 4000
WEEKS_PER_USER = (6, 20)

# ---------------------------------------------------------------------------
# INPUT BOUNDS: anything outside is treated as "not entered" server-side.
# ---------------------------------------------------------------------------
INPUT_RANGES = {
    "height_cm": (50, 250),
    "weight_kg": (20, 400),
    "neck_cm": (15, 80),
    "waist_cm": (30, 250),
    "hip_cm": (40, 250),
    "current_intake": (300, 10000),
    "exercise_sets": (0, 200),
    "age": (10, 100),
}
GENDERS = ("male", "female", "other")


def parse_number(value, field):
    """Float from a form string, or None if blank, non-numeric, nan/inf, or out of range."""
    try:
        v = float(str(value if value is not None else "").strip())
    except ValueError:
        return None
    lo, hi = INPUT_RANGES[field]
    return v if math.isfinite(v) and lo <= v <= hi else None


# ---------------------------------------------------------------------------
# PASSWORD POLICY: checked server-side wherever a new password is set.
# ---------------------------------------------------------------------------
PASSWORD_MIN_LENGTH = 8
_PW_RULES = [
    (re.compile(r"[A-Z]"), "Password must include an uppercase letter."),
    (re.compile(r"[a-z]"), "Password must include a lowercase letter."),
    (re.compile(r"[0-9]"), "Password must include a number."),
    (re.compile(r"[^A-Za-z0-9]"), "Password must include a symbol such as ! @ # $ %."),
]


def validate_password_policy(password):
    """(True, None) if the password is acceptable, else (False, reason)."""
    password = password or ""
    if len(password) < PASSWORD_MIN_LENGTH:
        return False, f"Password must be at least {PASSWORD_MIN_LENGTH} characters."
    for rx, msg in _PW_RULES:
        if not rx.search(password):
            return False, msg
    return True, None


def generate_password(length=12):
    """A random password that always satisfies validate_password_policy."""
    pools = ["ABCDEFGHJKLMNPQRSTUVWXYZ", "abcdefghijkmnopqrstuvwxyz", "23456789", "!@#$%&*?"]
    chars = [secrets.choice(p) for p in pools]
    chars += [secrets.choice("".join(pools)) for _ in range(length - len(pools))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)
