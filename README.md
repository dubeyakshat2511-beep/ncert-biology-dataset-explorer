# NCERT Biology Dataset Explorer (`RAG Under Pressure` — Task 02)

Validation and exploration utility for the **NCERT Biology RAG dataset** (`ncert-bio-v1`, Classes 11 & 12) built for GeekHaven OpenCode'26 (`opencodeiiita/RAGUnderPressure`).

## Setup & Run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 1. Full dataset validation & Page ID lookup
python explore_dataset.py --data-dir NCERT_RAG_DATA --manifest data/manifest.json --pages data/pages.jsonl --lookup-page-id ncert-bio-v1-C11-BIO-CH01-kebo101-P0002 --lookup-page-id ncert-bio-v1-C12-BIO-CH01-lebo101-P0002

# 2. Empty folder diagnostic test
python explore_dataset.py --data-dir empty_data --manifest data/manifest.json --pages data/pages.jsonl
