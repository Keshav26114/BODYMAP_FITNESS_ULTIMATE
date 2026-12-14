# Bodymap Fitness Ultimate

A weekly body tracker. Log any mix of four tests (exercise, BMI, body fat,
calories) and get live results while you type. Four neural networks read the
tests, and a fifth fuses them into a body profile. Every result is judged
against the goal you had **that week**.

![Python](https://img.shields.io/badge/python-3.10%2B-blue) ![License](https://img.shields.io/badge/license-MIT-green)

## Features

- **Four tests, five models.** Exercise volume across 44 exercises in 9 muscle groups. BMI. US Navy body fat. Calories against a goal-adjusted target. A transformer fusion model combines whichever tests you ran into one of five body profiles and plots you on a profile map.
- **Live analysis.** The Log page runs the real models as you type, without saving. Each field shows green, yellow or red validation.
- **Goal-aware results that keep their history.** Each week stores its goal. Changing your goal never rewrites past verdicts, notes or streaks. The next week you log uses the new goal, and its week-over-week trends compare against your previous values under that goal.
- **Results:**
  - goal verdict and readings with band scales
  - calorie ring, per-group volume bars and per-exercise breakdown
  - week-over-week trends and coaching notes
  - weekly streaks (good and bad) and a history chart
- **PDF reports.** A two-page PDF for any week, plus a print stylesheet.
- **Its own look.** Barlow and Barlow Condensed type (bundled, SIL Open Font License), scoreboard figures, ruler-tick details and squared controls instead of pills.
- **Themes per member.** Six palettes, light / dark / system mode, three text sizes and a reduce-motion switch, saved to the account. Admins set the site default.
- **Easy accounts:**
  - A default admin is created on first run.
  - Admins create members and can leave the password blank to issue a temporary one.
  - Admins reset forgotten passwords in one click.
  - Temporary and default passwords must be changed at next login.
  - Password fields include a strength checklist, a generator, show/hide and a match check.
- **Security basics:** CSRF on every POST, login throttling, hashed passwords, members can only see their own reports, and no third-party CDNs.

## Quick start

You need Python 3.10 or newer. Run every command from the project folder. The steps are the same on every system; only creating the environment, activating it and setting variables differ.

**macOS and Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**Windows (PowerShell)**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

If PowerShell refuses to run `Activate.ps1`, run `Set-ExecutionPolicy -Scope Process Bypass` once in that window. In Command Prompt use `.venv\Scripts\activate.bat` instead.

**Then, on any system** (with the environment active, `python` means the venv's Python):

```bash
python -m bodymap.data.generator     # ~52k simulated weeks from 4,000 people
python -m bodymap.ml.train           # ~3 min on a laptop CPU
python scripts/super_demo.py         # optional: 10 demo members, password Demo#2025
python -m bodymap.web                # http://127.0.0.1:5000
```

On macOS and Linux you can also use `make install data train run` (`make demo` for the demo members). Windows has no `make` by default, so use the commands above.

**PyTorch size.** On Windows and Linux without an NVIDIA GPU, the CPU build is much smaller: `pip install torch --index-url https://download.pytorch.org/whl/cpu` before `pip install -r requirements.txt`. On macOS the normal `pip install` is already CPU/Apple-silicon only.

### First login

The admin login is **`admin` / `Admin@123`**. You are asked to choose your own password straight away. Then use **Settings → Create member** (leave the password blank to get a temporary one) or **Log a week → New member**.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `BODYMAP_SECRET_KEY` | random per start | Session signing key. Set it so logins survive restarts. |
| `BODYMAP_DB_PATH` | `artifacts/bodymap.db` | SQLite database |
| `BODYMAP_ARTIFACT_DIR` | `artifacts/` | Dataset, checkpoints, metrics |
| `BODYMAP_ADMIN_USERNAME` / `BODYMAP_ADMIN_PASSWORD` | `admin` / `Admin@123` | First-run admin account |

Setting a variable for the current terminal:

| System | Example |
|---|---|
| macOS / Linux | `export BODYMAP_SECRET_KEY=change-me` |
| Windows PowerShell | `$env:BODYMAP_SECRET_KEY = "change-me"` |
| Windows Command Prompt | `set BODYMAP_SECRET_KEY=change-me` |
| `BODYMAP_HOST`, `PORT`, `FLASK_DEBUG` | `127.0.0.1`, `5000`, off | Server |

## Model results

Scores are on held-out users (people never seen in training): 7,768 test weeks.

| Branch | Accuracy | Macro-F1 |
| --- | --- | --- |
| Exercise | 97.8% | 0.968 |
| BMI | 93.6% | 0.919 |
| Body fat | 89.4% | 0.807 |
| Calories | 94.6% | 0.941 |

Body-profile accuracy grows with the number of tests: 73% with one test, 83% with two, 88% with three and 91% with all four. The goal-alignment head scores 72% / 80% / 86% / 92%. Re-run with `python -m bodymap.ml.evaluate`.

Where an exact formula applies (BMI, Navy body fat, calorie ratio), the published cutoffs set the label you see, so a number and its label never disagree. The model's own read is kept and feeds the fusion model.

## How it is built

```
bodymap/
  config.py        exercise catalogue, vocabularies, hyperparameters, input bounds, password policy
  rules.py         the one rulebook: formulas, bands, goal outcomes, trends (used by data, models and web)
  features.py      input vectors for each branch model
  data/generator.py  longitudinal simulation -> artifacts/data/raw/weekly_logs.csv
  ml/              models.py (residual MLP branches + transformer fusion), dataset.py, train.py, evaluate.py
  db/              schema.sql + database.py (SQLite, no ORM)
  web/             Flask app factory, routes/ (auth, main, settings, api), services/ (inference, insights,
                   streaks, charts, pdf, weeks), templates/, static/
scripts/           super_demo.py (demo data), auto_tester.py (models from the command line)
tests/             pytest suite
docs/              REFERENCES.md
```

**Branch models:** residual MLPs with LayerNorm and GELU that output 32-d embeddings. Training uses AdamW with one-cycle LR, label smoothing, class-balanced loss, and early stopping on macro-F1.

**Fusion model:** a 2-layer transformer over [CLS, 4 branch tokens, goal token], with learned "missing" tokens. Modality dropout during training lets any subset of tests work. It has three heads: archetype, goal alignment, and 2-D map position.

**Dataset:** each simulated person has a persona, a goal, adherence and reporting habits. Weight follows energy balance, waist and hip are back-solved from the Navy equations, about 15% of people switch goals, and tests go missing realistically. See [docs/REFERENCES.md](docs/REFERENCES.md).

## Testing

`python -m pytest -q` runs the suite. Tests that need trained models skip if none are found. A step-by-step manual testing guide is kept separately.

Bodymap Fitness Ultimate is a demonstration project, not medical advice.
