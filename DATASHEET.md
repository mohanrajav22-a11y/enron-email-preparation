# Datasheet: Enron Email Classification Dataset

- **Intern**: Mohanraja V.
- **Project Start Date**: Unknown / not recorded locally (prior 5,000-record sampling notebook and raw 375 MB Enron CSV are not present in this workspace; Stages 1–6 pipeline executed on `2026-12-15`)
- **Project Completion Date**: `2026-12-15`
- **Guide Version**: `2026-11-10`
- **GitHub Repository**: https://github.com/mohanrajav22-a11y/enron-email-preparation
- **Public Kaggle Notebook**: https://www.kaggle.com/code/mohanrajav/enron-email-preparation

---

## 1. Summary

- **Emails submitted**: **530** (stored in [`emails.csv`](emails.csv), spanning **144** distinct Enron employee mailboxes)
- **Number of uncertain / flagged hard-case emails (`unsure_note` non-empty)**: **107**
- **Human-verified records**: **530 / 530** (100% manually reviewed and confirmed individually; `197` unreviewed rows in `review/email_classification_review.csv` were withheld)

### Per-Category Counts (Matches `emails.csv` and `reports/category_distribution.csv` Exactly)

| Category | Group | Count | Percentage | Target / Constraint Status |
| :--- | :--- | ---: | ---: | :--- |
| `client_or_customer_conversation` | KEEP (Disallowed per Conflict B) | 0 | 0.00% | Excluded per mentor/project rule |
| `colleague_conversation` | KEEP | 58 | 10.94% | PASS (`<= 200` cap) |
| `vendor_or_partner_conversation` | KEEP | 62 | 11.70% | PASS (`>= 30` target) |
| `personal_conversation` | KEEP | 62 | 11.70% | PASS (`>= 30` target) |
| `mailing_list_discussion` | KEEP | 19 | 3.58% | All eligible sample candidates included |
| `chain_forward_by_person` | KEEP | 49 | 9.25% | — |
| `institution_notice` | KEEP | 58 | 10.94% | — |
| `workflow_notification` | KEEP | 32 | 6.04% | PASS (`>= 30` target) |
| `calendar_message` | KEEP | 39 | 7.36% | PASS (`>= 30` target) |
| `auto_reply` | KEEP | 4 | 0.75% | Sample shortage (`4 / 30` target) |
| `bounce` | BOUNCE | 3 | 0.57% | Sample shortage (`3 / 30` target) |
| `promotion` | DROP | 40 | 7.55% | — |
| `newsletter` | DROP | 58 | 10.94% | — |
| `phishing_scam` | DROP | 1 | 0.19% | — |
| `social_notification` | DROP | 35 | 6.60% | — |
| `survey_request` | DROP | 10 | 1.89% | — |
| `other_junk` | DROP | 0 | 0.00% | — |
| **Total** | — | **530** | **100.00%** | **All >= 500 requirements met** |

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
  - Final submitted human-verified dataset: **530** rows across **144** mailboxes.
- **Sampling Method**:
  1. **Initial sampling (`5,000` rows)**: Two-pass stratified-by-mailbox reservoir sampling (`random_seed = 42`, balanced mailbox quotas, maximum `34` emails per mailbox across `150` mailboxes, excluding `sent`, `sent_items`, and `_sent_mail` folders).
  2. **Stage 3 strategic selection (`727` rows)**: Excluding `51` secondary mass-blast timestamp/sender copies from sampling, selected 100% of rare-category candidates (`bounce`, `auto_reply`, `phishing_scam`, `survey_request`, `social_notification`, `mailing_list_discussion`) plus mailbox-diverse round-robin samples (`seed = 42`) for abundant categories (`<= 165` `colleague_conversation`), plus `21` Option-A `needs_client_exclusion_check` audit items.

---

## 3. Written Emails

- **No synthetic or artificially written emails were included.** All **530** records in [`emails.csv`](emails.csv) trace directly by original `file` key to [`enron_sample_5000.csv`](enron_sample_5000.csv) (`0` fabricated records).

---

## 4. Cleaning

Executed via [`scripts/stage2_prepare.py`](scripts/stage2_prepare.py) without modifying `enron_sample_5000.csv`:

- **Broken Unfolded Header Repair**: **2** records (e.g., `schwieger-j/calendar/2.`, `schwieger-j/calendar/4.`) had unfolded location lines inside headers prior to `Mime-Version:` repaired before RFC822 parsing so internal MIME/X-headers did not leak into the body.
- **Header Extraction & MIME Decoding**: Extracted `Message-ID` and `Date` (internal audit only), `From`, `To`, `Cc`, and `Subject` across `3,118` folded multiline headers. Decoded **9** MIME-encoded headers (`=?ANSI_X3.4-1968?Q?...?=`) and normalized Outlook smart-quote control bytes (`=01,` / `=01)`).
- **Encoding & Payload Decoding**: Decoded **226** quoted-printable or encoded payloads handling `cp1252`, `latin-1`, and `utf-8`.
- **HTML Conversion**: Converted **40** HTML-containing bodies into readable plain text (`0` remaining `<html`, `<body`, or `<div` tags).
- **Transport Header Stripping**: Stripped SMTP/POP3/Exchange transport blocks (`Return-Path:`, `Received:`, `X-Apparently-To:`, `X-Mailer:`, `X-MS-TNEF-Correlator:`, etc.) from **42** bodies while preserving **704** `-----Original Message-----` quoted reply blocks and **329** `Forwarded by` chains.
- **Missing Fields**: Never invented addresses. Across `5,000` parsed rows: `350` missing `To`, `178` missing `Subject`, `0` missing `From`. In the final `530` submitted rows: **48** missing `To` and **11** missing `Subject` (preserved as empty strings).
- **Duplicate Investigation & Removal**: Across the `4,032` non-owner rows, **222** duplicate-body pairs were audited in [`reports/stage2/duplicate_review.csv`](reports/stage2/duplicate_review.csv):
  - **166** confirmed exact duplicate emails (identical `From` + `Subject` + `Date` + normalized `Body`) → **Excluded**.
  - **56** non-exact body matches (`41` timestamp-drifted mass announcements, `10` sender-alias variants, `5` distinct-subject notices) → **Retained** in `cleaned_emails.csv` (with secondary mass-blast copies excluded from Stage 3 sampling).
- **Excluded Records (Stage 2 Total: 1,134)**:
  - Prohibited folders (`sent`, `sent_items`, `_sent_mail`, `drafts`, `deleted`, `trash`, `outbox`): **0** (already excluded in sample).
  - Mailbox-owner-authored emails in non-sent folders (primarily `all_documents` and `discussion_threads`, plus `11` personal self-sends): **968** → **Excluded** under Conflict A true received-only interpretation.
  - Empty bodies after cleaning: **0**.
  - Non-English emails: **0**.
  - Confirmed exact duplicates: **166**.
  - Remaining eligible cleaned pool: **3,866** emails.

---

## 5. Labelling

- **Human Annotator**: **Mohanraja V.** (verified every submitted record individually via [`scripts/review_ui.py`](scripts/review_ui.py) / [`scripts/review_helper.py`](scripts/review_helper.py), logged in [`review/review_audit_trail.csv`](review/review_audit_trail.csv)).
- **Time Spent**: Audit trail spans `2026-12-15T10:45:21Z` to `2026-12-15T16:42:05Z` (~5 hours 57 minutes elapsed wall-clock window including setup/breaks; exact active minutes not separately timed).
- **LLM / Automated Suggestions Used?**: Yes — context-aware suggestions (`suggested_category` + `classification_reason` + uncertainty flags) were generated in [`scripts/stage3_assist.py`](scripts/stage3_assist.py), with `human_verified_category` left **100% blank** until individual human verification.
- **Model & Prompt Used**: Guided by the Master Project Prompt (17-category taxonomy, full-context reading rule, Conflict B client exclusion) implemented in [`scripts/stage3_assist.py`](scripts/stage3_assist.py) alongside interactive triage prioritization in [`scripts/review_core.py`](scripts/review_core.py).
- **Suggested Labels Changed During Manual Review**: **12** changed (`518` approved unchanged; `530` total verified). Examples of changes include IT order confirmations (`arnold-j/all_documents/131.`, `colleague_conversation` → `workflow_notification`), corporate announcements (`causholli-m/inbox/370.`, `crandell-s/inbox/101.`, `staab-t/inbox/87.`, `colleague_conversation` → `institution_notice`), and meeting/scheduling updates (`geaccone-t/inbox/213.`, `lucci-p/inbox/40.`, `personal_conversation` → `calendar_message`).
- **Common Reasons for Uncertainty**:
  - `workflow_notification` vs. `institution_notice` for internal IT/system/payroll notices (`23` rows).
  - `mailing_list_discussion` vs. automated list `newsletter` (`19` rows).
  - Conflict B client/customer checks (`15` verified rows) distinguishing external regulators/counsel/vendors (`caiso.com`, `ercot.com`, `bpa.gov`, `brobeck.com`, `register.com`) from disallowed end clients.
  - `calendar_message` entries filed in `calendar` or written in prose without formal `CALENDAR ENTRY:` wrappers (`17` rows).
  - `survey_request` vs. `promotion`/`workflow_notification` (`10` rows).
  - Forwarded chains lacking `FW:`/`Fwd:` subject prefixes (`8` rows) and forwarded `bounce` transcripts (`2` rows).

---

## 6. Hard Cases

1. **`stokley-c/chris_stokley/volume_mang_/106.`** — Selected: `bounce`.
   Subject `FW: Returned mail: User unknown` is a forwarded non-delivery transcript (`chain_forward_by_person` wrapper around a genuine SMTP bounce payload).
2. **`lavorato-j/inbox/232.`** — Selected: `bounce`.
   Subject `Fw: Returned mail: see transcript for details` from `ktycholiz@houston.rr.com` forwards an automated mailer error transcript.
3. **`shackleton-s/brazil_trips/4.`** — Selected: `auto_reply`.
   Subject `Re:Financial Trading Issues in Brazil` looks like a normal reply, but the bilingual Portuguese/English body (`Resposta autom?tica... Automatic Reply: I will be out of the office...`) reveals an automated OOO responder.
4. **`presto-k/junk_e_mail/14.`** — Selected: `phishing_scam`.
   From `hotwebcash@lists.adversend.com` with innocuous subject `confirmation #87717`, but the body (`AWARD #XP359677P Congratulations! Our database has selected your name...`) is a deceptive prize-claim lure borderline with `promotion`/`other_junk`.
5. **`hyvl-d/all_documents/1095.`** — Selected: `vendor_or_partner_conversation`.
   From `grant_kolling@city.palo-alto.ca.us` regarding `Enfolio Master Firm Purchase/Sale Agreement`; mentions *"I'll pass on to my client"* (municipal attorney referring to the city as his client while negotiating a wholesale counterparty agreement).
6. **`ward-k/gas_customers___chris_foster/47.`** — Selected: `vendor_or_partner_conversation` *(flagged for mentor review)*.
   From `willwestern@email.msn.com` with subject `Customer info` and folder `gas_customers___chris_foster`; retained by human verification under Conflict B check, though the folder name suggests possible customer context.
7. **`arnold-j/all_documents/131.`** — Selected: `workflow_notification` (changed from `colleague_conversation`).
   Sent from `linda.zhou@enron.com` (looks like a colleague), but the body (`This is an automatic confirmation of the order you have placed using IT Central. Request Number: ECTH-4S5TZN`) is an automated IT workflow receipt.
8. **`gay-r/inbox/15.`** — Selected: `calendar_message` (changed from `newsletter` during manual review) *(flagged for mentor review)*.
   Subject `[enerfaxdaily] Natural Gas Futures Tumble...` from `enerfaxdaily@enerfax.com` is an external energy market digest; human reviewer changed it to `calendar_message`, logged transparently here for mentor audit.

---

## 7. Known Problems, Shortages & Mentor Review Items

- **Rare-Category Shortages in the 5,000-Email Sample**:
  - `auto_reply`: **4 / 30** target (`100%` of genuine automated OOO messages in the `3,866`-row eligible pool were verified and included; many keyword hits like `"out of the office"` were human team notices rather than auto-responders).
  - `bounce`: **3 / 30** target (`1` direct `postmaster@enron.com` DSN + `2` forwarded bounces; `100%` of eligible sample candidates included).
  - **Scope Note**: Because only `enron_sample_5000.csv` (and not the full 517,401-row / ~375 MB Kaggle CSV) is present in this workspace, this documents a **shortage within the 5,000-email stratified sample** rather than claiming the complete 517k corpus lacks 30 examples. No synthetic or misclassified records were added.
- **Conflicting Instructions Flagged for Mentor Confirmation**:
  - **Conflict A (Received-Only Interpretation)**: Excluded **968** emails where `From:` matched the mailbox owner (primarily in `all_documents` and `discussion_threads`) in addition to folder exclusions (`sent`, `sent_items`, `_sent_mail`).
  - **Conflict B (Client/Customer Exclusion)**: Excluded `client_or_customer_conversation` (`0` rows in `emails.csv`) and resolved all `21` `needs_client_exclusion_check` rows. Two borderline records (`ward-k/gas_customers___chris_foster/47.` and `hyvl-d/all_documents/1095.`) plus two manual label overrides of energy-news digests (`gay-r/inbox/15.`, `watson-k/e_mail_bin/612.`) are documented transparently for mentor review.
- **Unreviewed Buffer Records**: `197` of the `727` Stage 3 review candidates remain unverified (`60` `needs_human_review_uncertain`, `137` `pending_human_review`) and were strictly withheld from `emails.csv`.
- **Historical Corpus Limitations**: Enron dates from 1999–2002 (predating modern credential-phishing waves, explaining `1` `phishing_scam`), attachments were stripped in the CMU/Kaggle release, and `ANSI_X3.4-1968` encoding in original Exchange exports occasionally replaced non-ASCII accented characters with `?`.
