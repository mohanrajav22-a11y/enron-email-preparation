# Datasheet: Enron Email Classification Dataset

- **Intern**: Mohanraja V.
- **Project Start Date**: Unknown / not recorded locally (prior 5,000-record sampling notebook and raw 375 MB Enron CSV are not present in this workspace; Pass 1 pipeline executed `2026-12-15`, Pass 2 Ollama `qwen3.5:4b` re-assistance and full human re-verification completed `2026-12-21` to `2026-12-29`)
- **Project Completion Date**: `2026-12-29`
- **Guide Version**: `2026-11-10`
- **GitHub Repository**: https://github.com/mohanrajav22-a11y/enron-email-preparation
- **Public Kaggle Notebook**: https://www.kaggle.com/code/mohanrajav/enron-email
- **Kaggle Verification Dataset**: https://www.kaggle.com/datasets/mohanrajav/enron-verification-file

---

## 1. Summary

- **Emails submitted**: **722** (stored in [`emails.csv`](emails.csv), spanning **149** distinct Enron employee mailboxes)
- **Client exclusions removed during manual verification**: **5** (`EXCLUDE_CLIENT` out of `727` reviewed records; `0` unreviewed records)
- **Number of uncertain / flagged hard-case emails (`unsure_note` non-empty)**: **63**
- **Human-verified records**: **722 / 722** submitted (`727 / 727` reviewed in [`review/email_classification_review.csv`](review/email_classification_review.csv); `5` confirmed client records excluded)

### Per-Category Counts (Matches `emails.csv` and `reports/category_distribution.csv` Exactly)

| Category | Group | Count | Percentage | Target / Constraint Status |
| :--- | :--- | ---: | ---: | :--- |
| `client_or_customer_conversation` | KEEP (Disallowed per Conflict B) | 0 | 0.00% | Excluded per mentor/project rule (`5` removed as `EXCLUDE_CLIENT`) |
| `colleague_conversation` | KEEP | 110 | 15.24% | PASS (`<= 200` cap) |
| `vendor_or_partner_conversation` | KEEP | 64 | 8.86% | PASS (`>= 30` target) |
| `personal_conversation` | KEEP | 69 | 9.56% | PASS (`>= 30` target) |
| `mailing_list_discussion` | KEEP | 3 | 0.42% | — |
| `chain_forward_by_person` | KEEP | 26 | 3.60% | — |
| `institution_notice` | KEEP | 128 | 17.73% | — |
| `workflow_notification` | KEEP | 91 | 12.60% | PASS (`>= 30` target) |
| `calendar_message` | KEEP | 80 | 11.08% | PASS (`>= 30` target) |
| `auto_reply` | KEEP | 4 | 0.55% | Sample shortage (`4 / 30` target) |
| `bounce` | BOUNCE | 3 | 0.42% | Sample shortage (`3 / 30` target) |
| `promotion` | DROP | 58 | 8.03% | — |
| `newsletter` | DROP | 81 | 11.22% | — |
| `phishing_scam` | DROP | 0 | 0.00% | — |
| `social_notification` | DROP | 2 | 0.28% | — |
| `survey_request` | DROP | 0 | 0.00% | — |
| `other_junk` | DROP | 3 | 0.42% | — |
| **Total** | — | **722** | **100.00%** | **All >= 500 requirements met** |

---

## 2. Sources

- **Original Dataset Name & URL**: Enron Email Dataset (Carnegie Mellon University / CALO Project) — https://www.cs.cmu.edu/~enron/
- **Kaggle Mirror URL**: https://www.kaggle.com/datasets/wcukierski/enron-email-dataset
- **Licence / Public Record Status (verified from CMU & Kaggle)**:
  - **Kaggle Listing**: `Data files © Original Authors` (`wcukierski/enron-email-dataset`).
  - **Underlying Provenance**: Collected and made public by the U.S. Federal Energy Regulatory Commission (FERC) during its western energy market investigation, placed in the **public domain** as a public record, and distributed by CMU for research and NLP education with the request to respect individual privacy.
- **Download Date**: Unknown / not recorded locally (original ~375 MB Kaggle CSV download metadata is not stored in this workspace).
- **Version / Working Filename**: `enron_sample_5000.csv` (14,027,625 bytes; derived locally prior to this workflow from Kaggle `wcukierski/enron-email-dataset` `emails.csv`, ~375 MB).
- **Original Rows Available**: **517,401** rows in Kaggle `wcukierski/enron-email-dataset` (verified from Kaggle dataset metadata).
- **Rows Taken**:
  - Initial stratified sample: **5,000** rows across **150** mailboxes.
  - Stage 2 eligible cleaned pool: **3,866** rows.
  - Stage 3 strategic review batch: **727** rows across **149** mailboxes.
  - Final submitted human-verified dataset: **722** rows across **149** mailboxes (`5` excluded as confirmed client/customer emails).
- **Sampling Method**:
  1. **Initial sampling (`5,000` rows)**: Two-pass stratified-by-mailbox reservoir sampling (`random_seed = 42`, balanced mailbox quotas, maximum `34` emails per mailbox across `150` mailboxes, excluding `sent`, `sent_items`, and `_sent_mail` folders).
  2. **Stage 3 strategic selection (`727` rows)**: Excluding `51` secondary mass-blast timestamp/sender copies from sampling, selected 100% of rare-category candidates (`bounce`, `auto_reply`, `phishing_scam`, `survey_request`, `social_notification`, `mailing_list_discussion`) plus mailbox-diverse round-robin samples (`seed = 42`) across `149` mailboxes.

---

## 3. Written Emails

- **No synthetic or artificially written emails were included.** All **722** records in [`emails.csv`](emails.csv) trace directly by original `file` key to [`enron_sample_5000.csv`](enron_sample_5000.csv) (`0` fabricated records).

---

## 4. Cleaning

Executed via [`scripts/stage2_prepare.py`](scripts/stage2_prepare.py) without modifying `enron_sample_5000.csv`:

- **Broken Unfolded Header Repair**: **2** records (`schwieger-j/calendar/2.`, `schwieger-j/calendar/4.`) had unfolded location lines inside headers prior to `Mime-Version:` repaired before RFC822 parsing so internal MIME/X-headers did not leak into the body.
- **Header Extraction & MIME Decoding**: Extracted `Message-ID` and `Date` (internal audit only), `From`, `To`, `Cc`, and `Subject` across `3,118` folded multiline headers. Decoded **9** MIME-encoded headers (`=?ANSI_X3.4-1968?Q?...?=`) and normalized Outlook smart-quote control bytes (`=01,` / `=01)`).
- **Encoding & Payload Decoding**: Decoded **226** quoted-printable or encoded payloads handling `cp1252`, `latin-1`, and `utf-8`.
- **HTML Conversion**: Converted **40** HTML-containing bodies into readable plain text (`0` remaining `<html`, `<body`, or `<div` tags).
- **Transport Header Stripping**: Stripped SMTP/POP3/Exchange transport blocks (`Return-Path:`, `Received:`, `X-Apparently-To:`, `X-Mailer:`, `X-MS-TNEF-Correlator:`, etc.) from **42** bodies while preserving **704** `-----Original Message-----` quoted reply blocks and **329** `Forwarded by` chains.
- **Missing Fields**: Never invented addresses. Across `5,000` parsed rows: `350` missing `To`, `178` missing `Subject`, `0` missing `From`. In the final `722` submitted rows: **75** missing `To` and **12** missing `Subject` (preserved as empty strings).
- **Duplicate Investigation & Removal**: Across the `4,032` non-owner rows, **222** duplicate-body pairs were audited in [`reports/stage2/duplicate_review.csv`](reports/stage2/duplicate_review.csv):
  - **166** confirmed exact duplicate emails (identical `From` + `Subject` + `Date` + normalized `Body`) → **Excluded**.
  - **56** non-exact body matches (`41` timestamp-drifted mass announcements, `10` sender-alias variants, `5` distinct-subject notices) → **Retained** in `cleaned_emails.csv` (with secondary mass-blast copies excluded from Stage 3 sampling).
- **Excluded Records (Stage 2 Total: 1,134; Stage 3 Client Exclusions: 5)**:
  - Prohibited folders (`sent`, `sent_items`, `_sent_mail`, `drafts`, `deleted`, `trash`, `outbox`): **0** (already excluded in sample).
  - Mailbox-owner-authored emails in non-sent folders (`all_documents`, `discussion_threads`, `calendar`, etc., plus `11` personal self-sends): **968** → **Excluded** under Conflict A true received-only interpretation.
  - Empty bodies / Non-English after cleaning: **0**.
  - Confirmed exact duplicates: **166**.
  - Manual Conflict B client exclusions during Pass 2 review (`EXCLUDE_CLIENT`): **5** (`brawner-s/misc/6.`, `farmer-d/tufco/727.`, `lokay-m/tw_commercial_group/242.`, `pimenov-v/inbox/98.`, `ward-k/gas_customers___chris_foster/47.`).

---

## 5. Labelling

- **Human Annotator**: **Mohanraja V.** (verified every record individually in Pass 2 using [`scripts/review_ui.py`](scripts/review_ui.py) with a 3-second reading dwell lock, disabled `Enter` blind-submit, two-step category confirmation, and per-email duration logging in [`review/review_audit_trail.csv`](review/review_audit_trail.csv)).
- **Time Spent (Pass 2 Audited Durations)**:
  - **747** logged Pass 2 review events across `2026-12-21` (`42`), `2026-12-23` (`6`), `2026-12-27` (`681`), and `2026-12-29` (`18`).
  - **Minimum duration**: `3.29s` (`0` events `<= 2s`, `0` events `< 3s`).
  - **Median**: `17.63s` per email | **Mean**: `34.57s` per email.
  - **Active review time**: **5.21 hours** (capping `8` idle pauses `> 180s` at `180s`; **7.17 hours** raw elapsed sum).
- **LLM Suggestions Used?**: Yes — Pass 1 (`reports/stage3/pass1_archive/`) used deterministic Python context rules; Pass 2 **replaced those suggestions** by running local **Ollama `qwen3.5:4b`** (`digest d8b0f5e9760c`, `http://127.0.0.1:11434/api/chat`, `think=False`, `format="json"`, `temperature=0.0`, `num_ctx=8192`) in [`scripts/stage3_assist.py`](scripts/stage3_assist.py) across all `727` rows (`1163.9s` + `148` cached initial rows), resetting `human_verified_category` to `0 / 727` before Pass 2 manual verification.
- **Prompt Used**: 16-category Enron taxonomy system prompt instructing `qwen3.5:4b` to inspect `From`, `To` (truncated at `400` chars + recipient count), `Subject`, `Body[:2000]`, and folder hint, distinguishing automated alerts (`concureworkplace.com`, `arsystem`, `datek`), commercial offers (`southwest.com`), and market digests (`PowerMarketers`, `Enerfax`, `NYTimes`) from personal/vendor conversations, and flagging potential clients (`client_check=true`).
- **Suggested Labels Changed During Pass 2 Manual Review**: **250** changed (`472` approved unchanged, `5` excluded as `EXCLUDE_CLIENT`; `722` included).
- **Common Reasons for Uncertainty (`63` rows with `unsure_note`)**:
  - Conflict B client/customer checks on external energy/counterparty/legal emails (`caiso.com`, `ercot.com`, `bpa.gov`, `brobeck.com`, `txu.com`, `spragueenergy.com`).
  - Distinguishing automated `workflow_notification` alerts from company-wide `institution_notice` announcements.
  - Forwarded bounces (`stokley-c/.../106.`, `lavorato-j/inbox/232.`) vs `chain_forward_by_person`.
  - Short one-line calendar stubs (`schwieger-j/calendar/2.`, `semperger-c/calendar/10.`) vs full `calendar_message` invites.

---

## 6. Hard Cases

1. **`tycholiz-b/inbox/393.`** — Selected: `workflow_notification`.
   From `enron_update@concureworkplace.com` (`<<Concur Expense Document>> - September/October expenses`). External vendor domain, but automated expense-approval workflow alert rather than a human vendor conversation.
2. **`kuykendall-t/discussion_threads/51.`** — Selected: `promotion`.
   From `special-offers-help@mail.southwest.com` (`Four Exciting Offers From Southwest Airlines`). Commercial airline fare sale rather than a partner communication or newsletter.
3. **`symes-k/all_documents/1017.`** — Selected: `newsletter`.
   From `pmadpr@worldnet.att.net` (`PowerMarketers.com Daily Power Report`). Sent from a personal ISP domain (`worldnet.att.net`), which misled domain-based heuristics in Pass 1, but body content is a daily industry news digest.
4. **`lucci-p/inbox/183.`** — Selected: `colleague_conversation` (changed from `institution_notice`).
   From `chairman.ken@enron.com` (`Enron Announces Plans to Merge with Dynegy` to `dl-ga-all_enron_worldwide2@enron.com`). Borderline between `institution_notice` and internal bulk mail; updated to `colleague_conversation` per mentor feedback.
5. **`stokley-c/chris_stokley/volume_mang_/106.`** — Selected: `bounce`.
   Subject `FW: Returned mail: User unknown` wraps an automated mailer failure transcript inside a person-to-person forward.
6. **`shackleton-s/brazil_trips/4.`** — Selected: `auto_reply`.
   Subject `Re:Financial Trading Issues in Brazil` looks like a human reply, while the bilingual Portuguese/English body (`Resposta autom?tica... Automatic Reply`) is an automated OOO responder.
7. **`hyvl-d/all_documents/1095.`** — Selected: `vendor_or_partner_conversation`.
   From `grant_kolling@city.palo-alto.ca.us` (`Enfolio Master Firm Purchase/Sale Agreement`). Municipal counsel mentions *"my client"* referring to the City as a wholesale counterparty rather than an Enron retail client.
8. **`schwieger-j/calendar/2.`** — Selected: `other_junk` (changed from `calendar_message`).
   Subject `HPL Kick-Off Meeting EB24c2`, but body is only `'Email sent by Lisa Lunz x35634'` without date/time/meeting body details, classified by the reviewer as `other_junk` stub noise.

---

## 7. Known Problems, Shortages & Mentor Review Items

- **Rare-Category Shortages in the 5,000-Email Sample**:
  - `auto_reply`: **4 / 30** target (`100%` of genuine automated OOO messages in the `3,866`-row eligible pool are included).
  - `bounce`: **3 / 30** target (`1` direct `postmaster@enron.com` DSN + `2` forwarded bounces; `3` false-positive `qwen3.5:4b` bounce hallucinations on Gap/Citibank/WEN emails were caught and corrected to `workflow_notification` / `calendar_message`).
  - **Scope Note**: Because only `enron_sample_5000.csv` (and not the full 517,401-row / ~375 MB Kaggle CSV) is present in this workspace, this documents a **shortage within the 5,000-email stratified sample** rather than claiming the complete 517k corpus lacks 30 examples. No synthetic or misclassified records were added.
- **Conflicting Instructions & Taxonomy Boundaries**:
  - **Conflict A (Received-Only)**: Excluded `968` mailbox-owner-authored emails found in non-sent folders.
  - **Conflict B (Client Exclusion)**: Excluded `5` confirmed client/customer emails (`EXCLUDE_CLIENT`) and assigned `0` `client_or_customer_conversation` labels.
  - **Corporate Bulk Mail & Domain-Boundary Audit**: Following mentor feedback on `lucci-p/inbox/183.` (`colleague_conversation`), note that other official HR/benefits/executive broadcasts (`enron.announcements@` / `chairman.ken@`) were retained under `institution_notice` where they convey formal corporate policy/benefits notices. Additionally, an automated domain-vs-category spot-check (`reports/stage4_anomaly_check.csv`, reduced from `76` to `68` flagged rows after targeted review) remains logged transparently for edge cases such as external regulatory notices (`ercot-iso.com`, `nymex.com`) or internal emails discussing external counterparties.
- **Historical Corpus Limitations**: Enron spans 1999–2002 (explaining `0` modern `phishing_scam` items in the verified set), attachments were omitted in the source release, and `ANSI_X3.4-1968` encoding occasionally replaced non-ASCII accented characters with `?`.
