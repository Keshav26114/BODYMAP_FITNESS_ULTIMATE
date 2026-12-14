PY ?= python

.PHONY: install data train evaluate demo run test lint format all
install:      ## install dependencies
	$(PY) -m pip install -r requirements.txt
data:         ## build the synthetic dataset (artifacts/data/raw/weekly_logs.csv)
	$(PY) -m bodymap.data.generator
train:        ## train the 4 branch models + fusion model
	$(PY) -m bodymap.ml.train
evaluate:     ## re-score the saved models on the held-out test users
	$(PY) -m bodymap.ml.evaluate
demo:         ## add 10 demo members with 6 weeks of history (password Demo#2025)
	$(PY) scripts/super_demo.py
run:          ## start the web app on http://127.0.0.1:5000
	$(PY) -m bodymap.web
test:         ## run the test suite
	$(PY) -m pytest -q
lint:         ## check Python style (ruff)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
format:       ## format Python (ruff) and JS/CSS (prettier, needs Node)
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .
	npx --yes prettier@3.3.3 --write "bodymap/web/static/**/*.{js,css}"
all: install data train test
