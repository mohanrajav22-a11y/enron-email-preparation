# Enron-Email-Classification

Curated, parsed, cleaned, and **individually human-verified** 722-email classification dataset derived from the [Enron Email Corpus](https://www.cs.cmu.edu/~enron/) ([Kaggle mirror](https://www.kaggle.com/datasets/wcukierski/enron-email-dataset)).

## Deliverable Links
- **GitHub Repository**: https://github.com/mohanrajav22-a11y/enron-email-preparation
- **Public Kaggle Notebook**: https://www.kaggle.com/code/mohanrajav/enron-email-preparation

## Repository Structure

```text
Enron-Email-Classification/
|-- emails.csv                              # Final 722 human-verified emails (8 exact columns)
|-- DATASHEET.md                            # Complete dataset documentation & Pass 2 audit counts
|-- README.md                               # Project overview & reproducibility guide
|
|-- notebook/
|   |-- enron_email_preparation.ipynb       # Executed end-to-end preparation notebook (Kaggle-ready)
|
|-- reports/
|   |-- validation_report.csv               # 15-check dataset quality validation report
|   |-- category_distribution.csv           # Exact category counts, percentages & target status
|   |-- audit/                              # Stage 1 non-destructive audit reports
|   |-- stage2/                             # Stage 2 parsing, duplicate & client audit reports
|   |-- stage3/                             # Stage 3 Qwen 3.5 4B summary, exclusions & Pass 1 archive
|
|-- review/
|   |-- email_classification_review.csv     # 727-row intermediate review file (727/727 verified)
|   |-- email_classification_review_verified.csv
|   |-- review_audit_trail.csv            # Append-only audit log with per-email review_duration_sec
|
|-- scripts/
|   |-- stage1_audit.py                     # Stage 1 non-destructive audit
|   |-- stage2_prepare.py                   # Stage 2 RFC822 parsing, HTML/MIME cleaning & filtering
|   |-- stage3_assist.py                    # Stage 3 Ollama qwen3.5:4b suggestion pipeline
|   |-- review_core.py                      # Shared triage priority, atomic save & audit trail core
|   |-- review_ui.py                        # Pass 2 browser workbench (3s dwell lock + duration logging)
|   |-- review_helper.py                    # CLI batch verification helper
|   |-- stage4_validate_export.py           # Stage 4 15-check validator & emails.csv exporter
```

## Dataset Summary
- **Final Submitted Rows**: `722` emails across `149` Enron mailboxes (`0` synthetic/fabricated emails, `0` sent-folder or owner-authored emails, `0` exact duplicates, `0` empty bodies, `5` client emails excluded via `EXCLUDE_CLIENT`, `0` unreviewed records).
- **Schema (`emails.csv`)**: `key,source,subject,body,from_address,to_addresses,category,unsure_note`
- **Suggestion Model & Human Verification**: Pass 2 suggestions were generated locally with **Ollama `qwen3.5:4b`** (`scripts/stage3_assist.py`), then every single record (`727 / 727`) was individually reviewed and verified by **Mohanraja V.** (`472` approved unchanged, `250` corrected, `5` `EXCLUDE_CLIENT`; `0` decisions `< 3s`, median `17.63s`/email, `5.21` active capped hours logged in `review/review_audit_trail.csv`).

## Reproducing the Pipeline Locally

```powershell
# Stage 1: Non-destructive audit
python scripts/stage1_audit.py

# Stage 2: Parsing, HTML/MIME cleaning & exact-duplicate/owner filtering
python scripts/stage2_prepare.py

# Stage 3: Ollama qwen3.5:4b classification assistance
python scripts/stage3_assist.py --mode reclassify-existing --reset-verified

# Manual Verification (Browser Batch Workbench with 3s dwell guard & duration logging)
python scripts/review_ui.py

# Stage 4: 15-check quality validation & final export
python scripts/stage4_validate_export.py
```

See [DATASHEET.md](DATASHEET.md) for full provenance, license details, cleaning counts, hard cases, and documented rare-category shortages (`auto_reply`: 4/30, `bounce`: 3/30 in the 5,000-email sample).
