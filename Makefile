.PHONY: all ingest train test serve frontend run clean

PYTHON ?= .venv/bin/python

all: test run

ingest:
	cd nvsi-project/backend && PYTHONPATH=. ../../$(PYTHON) main.py ingest --provider synthetic --symbol NIFTY --snapshots 50

train:
	cd nvsi-project/backend && PYTHONPATH=. ../../$(PYTHON) main.py train --model transformer --mode active --symbol NIFTY
	cd nvsi-project/backend && PYTHONPATH=. ../../$(PYTHON) main.py train --model transformer --mode uniform --symbol NIFTY

test:
	cd nvsi-project/backend && PYTHONPATH=. ../../$(PYTHON) -m pytest -v

serve:
	cd nvsi-project/backend && PYTHONPATH=. ../../$(PYTHON) main.py serve --host 127.0.0.1 --port 8000

frontend:
	cd nvsi-project/frontend && npm run dev

run:
	./run.sh

clean:
	rm -rf nvsi-project/backend/nvsi.db nvsi-project/backend/checkpoints nvsi-project/frontend/dist
