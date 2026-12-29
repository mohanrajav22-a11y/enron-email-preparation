# Stage 3 Summary (Pass 2): Ollama `qwen3.5:4b` Classification Assistance

- **Model**: `qwen3.5:4b` via local Ollama (`http://127.0.0.1:11434/api/chat`, `think=False`, `format="json"`, `temperature=0.0`).
- **Review file**: `review/email_classification_review.csv` (**727** rows).
- **Human verification status**: `human_verified_category` reset to **0 / 727** pending genuine Pass 2 manual review.
- **Elapsed inference runtime**: `1164.0s` (cached at `work/stage3/qwen35_4b_cache.jsonl`).
- **Verification queue breakdown**:
  - `recheck_required`: 659
  - `needs_human_review_uncertain`: 1
  - `needs_client_exclusion_check`: 67

## Suggested Category Distribution (`qwen3.5:4b`)
| Category | Suggested Count |
| :--- | ---: |
| `client_or_customer_conversation` | 0 |
| `colleague_conversation` | 128 |
| `vendor_or_partner_conversation` | 74 |
| `personal_conversation` | 49 |
| `mailing_list_discussion` | 9 |
| `chain_forward_by_person` | 35 |
| `institution_notice` | 50 |
| `workflow_notification` | 108 |
| `calendar_message` | 73 |
| `auto_reply` | 4 |
| `bounce` | 19 |
| `promotion` | 37 |
| `newsletter` | 94 |
| `phishing_scam` | 0 |
| `social_notification` | 6 |
| `survey_request` | 9 |
| `other_junk` | 32 |