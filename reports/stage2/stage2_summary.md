# Stage 2 Summary: Parsing, Cleaning & Eligibility Filtering

## 1. Input & Non-Destructive Handling
- Source dataset: `enron_sample_5000.csv` (**5000** rows, unmodified).
- Unique original keys preserved: **5000**.

## 2. Parsing & Cleaning Metrics (All 5,000 Parsed Rows)
- Broken unfolded headers repaired before RFC822 parsing: **2**
- MIME-encoded headers decoded (`=?...?=`): **9**
- Quoted-printable / encoded payloads decoded: **226**
- HTML bodies converted to plain text: **40**
- SMTP/POP3 transport header noise stripped from bodies: **42**

## 3. Eligibility Filtering Waterfall
| Step | Count | Notes |
| :--- | ---: | :--- |
| Source sample rows | 5000 | `enron_sample_5000.csv` |
| Prohibited folders excluded | -0 | `sent`, `sent_items`, `_sent_mail`, `drafts`, `deleted`, `trash`, `outbox` |
| Confirmed owner-authored excluded | -968 | Mailbox owner in `From:` (received-only rule) |
| Empty bodies excluded | -0 | After HTML & transport stripping |
| Non-English excluded | -0 | ASCII & stopword check |
| Confirmed exact duplicates excluded | -166 | Identical `From` + `Subject` + `Date` + `Body` |
| **Remaining eligible emails** | **3866** | Stored in `work/stage2/cleaned_emails.csv` |

## 4. Duplicate-Body Investigation (`220` Candidates in Non-Owner Pool)
- `exact_duplicate_same_from_subj_date_body`: **166** → **Excluded** (`confirmed_exact_duplicate_email`).
- `same_from_subject_body_diff_date`: **41** → **Retained** (mass announcements or repeated notices with differing delivery timestamps; logged in `duplicate_review.csv`).
- `same_subject_body_diff_sender`: **10** → **Retained** (alias/system sender differences; logged in `duplicate_review.csv`).
- `same_body_diff_subject`: **5** → **Retained** (distinct subjects such as different survey dates or Critical vs Non-Critical notices).

## 5. Option-A Client/Customer Audit (Retained for Manual Review)
- `needs_client_exclusion_check` (external business cues): **91**
- `internal_or_mixed_mention_review`: **22**
- `false_positive_automated_or_junk`: **29**
- All retained in `work/stage2/cleaned_emails.csv` and documented in `reports/stage2/client_email_audit.csv`. No automatic exclusion applied to regulators, counsel, vendors, or partners.
