# Bellhaven website to CRM sync

Keeps the CRM in line with the Bellhaven website. A daily job finds differences and queues them;
a person approves or rejects each one in a small app; only approved changes are written to the CRM.

## Commands (run inside this folder, with the virtual environment active)
| What | Command |
|---|---|
| One-time setup | `python3 -m venv .venv` then `source .venv/bin/activate` then `pip install -r requirements.txt` |
| Check token, API and website | `python check_setup.py` |
| Find proposals (safe, never writes to CRM) | `python run_pipeline.py` |
| Review and approve | `streamlit run review_app.py` |

Put your API token in `token.txt` (one line). It is excluded from git.

## Files
- `scraper.py` crawls the website and extracts name, address, city, state, zip, care offerings.
- `matcher.py` links locations to accounts and classifies them (see WRITEUP.md for the rules).
- `run_pipeline.py` the daily job. Writes `output/website_locations.csv`, `output/match_report.csv`.
- `review_app.py` the approval app. `applier.py` does the actual writes.
- `store.py` keeps every proposal and decision in `state.db`, which makes re-runs safe.
- `schedule/crontab.txt` and `.github/workflows/daily-sync.yml` daily schedule options.
