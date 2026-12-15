# Stage 3 Summary: Candidate Selection & Classification Assistance

- Source cleaned pool: `3866` rows (`3815` after excluding secondary mass-blast timestamp copies from sampling).
- Review file generated: `review/email_classification_review.csv` (**727** emails across **149** employee mailboxes).
- `human_verified_category` left **100% blank** pending manual human verification.
- Verification status breakdown:
  - `pending_human_review`: 556
  - `needs_human_review_uncertain`: 150
  - `needs_client_exclusion_check`: 21

## Selected Review Distribution by Suggested Category
| Category | Eligible Pool (No Mass-Blast Copies) | Selected for Review |
| :--- | ---: | ---: |
| `client_or_customer_conversation` | 0 | 0 |
| `colleague_conversation` | 1838 | 165 |
| `vendor_or_partner_conversation` | 692 | 80 |
| `personal_conversation` | 161 | 65 |
| `mailing_list_discussion` | 19 | 19 |
| `chain_forward_by_person` | 508 | 60 |
| `institution_notice` | 186 | 55 |
| `workflow_notification` | 66 | 65 |
| `calendar_message` | 96 | 65 |
| `auto_reply` | 4 | 4 |
| `bounce` | 3 | 3 |
| `promotion` | 40 | 40 |
| `newsletter` | 156 | 60 |
| `phishing_scam` | 1 | 1 |
| `social_notification` | 35 | 35 |
| `survey_request` | 10 | 10 |
| `other_junk` | 0 | 0 |