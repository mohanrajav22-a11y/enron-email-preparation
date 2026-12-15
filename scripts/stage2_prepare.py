"""
Stage 2: Email Parsing, Cleaning & Eligibility Filtering

Reads enron_sample_5000.csv (never modified), applies:
1. Broken-header repair + RFC822 header parsing (folded headers, MIME decoding).
2. Charset / quoted-printable decoding + HTML-to-plain-text conversion.
3. Transport-header stripping in body while preserving forwarded/quoted replies & signatures.
4. Confirmed owner-authored exclusion (968 rows from Stage 1 audit).
5. Exact-duplicate investigation & exclusion (only confirmed exact duplicates:
   identical normalized From + Subject + Date + Body).
6. Option-A client/customer candidate flagging (91 rows marked
   needs_client_exclusion_check, preserved for manual review).

Outputs:
  work/stage2/parsed_emails.csv
  work/stage2/cleaned_emails.csv
  reports/stage2/excluded_records_audit.csv
  reports/stage2/client_email_audit.csv
  reports/stage2/duplicate_review.csv
  reports/stage2/eligibility_report.csv
  reports/stage2/stage2_summary.md
"""

from __future__ import annotations

import csv
import email
import hashlib
import html
import quopri
import re
from collections import Counter, defaultdict
from email import policy
from email.header import decode_header
from html.parser import HTMLParser
from pathlib import Path

csv.field_size_limit(10**7)

BASE_DIR = Path(__file__).resolve().parent.parent
INPUT_CSV = BASE_DIR / "enron_sample_5000.csv"
OWNER_AUDIT_CSV = BASE_DIR / "reports" / "audit" / "owner_sender_report.csv"
STAGE1_CLIENT_CSV = BASE_DIR / "reports" / "audit" / "client_email_audit.csv"

WORK_DIR = BASE_DIR / "work" / "stage2"
REPORT_DIR = BASE_DIR / "reports" / "stage2"

SOURCE_NAME = "Enron Email Corpus"

PROHIBITED_FOLDER_TOKENS = {
    "sent",
    "sent_items",
    "_sent_mail",
    "sent_mail",
    "drafts",
    "deleted_items",
    "deleted",
    "trash",
    "outbox",
}
INBOX_FOLDERS = {"inbox", "notes_inbox", "old_inbox"}
CATCHALL_FOLDERS = {"all_documents", "discussion_threads"}
JUNK_RECEIVED_SUBPATHS = {"inbox/junk", "inbox/junk_file", "e_mail_bin", "junk_e_mail", "junk"}

RE_HTML_TAG = re.compile(r"<(?:html|head|body|div|p|br|table|tr|td|span|font|a\s+href)\b", re.I)
RE_MIME_HDR = re.compile(r"=\?[^?]+\?[bqBQ]\?[^?]*\?=")
RE_HDR_LINE = re.compile(r"^[A-Za-z][A-Za-z0-9-]*:")

TRANSPORT_HEADER_PREFIXES = (
    "return-path:",
    "received:",
    "x-apparently-to:",
    "x-track:",
    "x-uidl:",
    "x-mailer:",
    "x-mimeole:",
    "x-priority:",
    "x-msmail-priority:",
    "x-originating-ip:",
    "x-proxy:",
    "x-sender:",
    "mime-version:",
    "content-type:",
    "content-transfer-encoding:",
    "message-id:",
    "delivered-to:",
    "precedence:",
    "errors-to:",
    "list-unsubscribe:",
    "list-help:",
    "list-post:",
    "list-subscribe:",
    "list-id:",
    "list-archive:",
    "sender:",
    "status:",
    "x-e-groups-return:",
    "x-yahoo-profile:",
    "mailing-list:",
    "domainkey-signature:",
    "content-class:",
    "x-ms-has-attach:",
    "x-ms-tnef-correlator:",
    "thread-topic:",
    "thread-index:",
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False
        self._link_href: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in {"script", "style", "head"}:
            self._skip = True
        elif t in {"br", "p", "div", "tr", "li", "h1", "h2", "h3", "h4", "hr"}:
            self._chunks.append("\n")
        elif t == "td":
            self._chunks.append(" ")
        elif t == "a":
            href = dict(attrs).get("href")
            if href and href.lower().startswith(("http://", "https://", "mailto:")):
                self._link_href = href

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in {"script", "style", "head"}:
            self._skip = False
        elif t in {"p", "div", "tr", "li", "table", "h1", "h2", "h3", "h4"}:
            self._chunks.append("\n")
        elif t == "a" and self._link_href:
            self._chunks.append(f" ({self._link_href})")
            self._link_href = None

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._chunks.append(data)

    def get_text(self) -> str:
        text = html.unescape("".join(self._chunks))
        text = text.replace("\xa0", " ")
        text = re.sub(r"[ \t]+\n", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        return text.strip()


def html_to_text(raw_body: str) -> str:
    parser = _TextExtractor()
    parser.feed(raw_body)
    parser.close()
    return parser.get_text()


def repair_broken_headers(raw_msg: str) -> tuple[str, bool]:
    """
    Fix Enron records where an unfolded line inside a header (e.g. Subject location
    like 'EB24c2' before 'Mime-Version:') caused Python's email parser to stop early.
    """
    # Only scan before first blank line if X-FileName/Mime-Version appears after an unindented non-header line
    lines = raw_msg.splitlines(keepends=True)
    # Check first 45 lines up to X-FileName:
    repaired = False
    x_fn_idx = None
    for i, ln in enumerate(lines[:60]):
        if ln.lower().startswith("x-filename:"):
            x_fn_idx = i
            break
    if x_fn_idx is not None:
        # Check if there is an empty line or broken non-header line before Mime-Version/X-From
        for i in range(1, x_fn_idx):
            s = lines[i]
            if s.strip() == "":
                # Only treat blank line as header break if next line is Mime-Version or X-From
                if i + 1 < x_fn_idx and RE_HDR_LINE.match(lines[i + 1]):
                    lines[i] = " \n"
                    repaired = True
            elif not s[0].isspace() and not RE_HDR_LINE.match(s):
                lines[i] = " " + s
                repaired = True
    if repaired:
        return "".join(lines), True
    return raw_msg, False


def clean_control_chars(text: str) -> str:
    # Fix Outlook/ANSI_X3.4-1968 smart-quote artifacts (=01, -> ', =01) -> -)
    text = text.replace("\x01,", "'").replace("\x01)", " - ")
    # Remove other non-printable control chars except \n, \r, \t
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    return text


def decode_mime_header(value: str | None) -> str:
    if not value:
        return ""
    parts = []
    for chunk, charset in decode_header(value):
        if isinstance(chunk, bytes):
            enc = charset or "utf-8"
            try:
                parts.append(chunk.decode(enc, errors="replace"))
            except LookupError:
                parts.append(chunk.decode("utf-8", errors="replace"))
        else:
            parts.append(chunk)
    decoded = " ".join("".join(parts).split())
    return clean_control_chars(decoded)


def extract_clean_addresses(header_val: str) -> str:
    """Return semicolon-separated email addresses if extractable, else normalized raw value."""
    if not header_val:
        return ""
    addrs = re.findall(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}", header_val)
    if addrs:
        # Preserve order while deduplicating exact duplicates
        seen: list[str] = []
        for a in addrs:
            al = a.lower()
            if al not in seen:
                seen.append(al)
        return "; ".join(seen)
    return header_val.strip()


def classify_folder(key: str) -> tuple[str, str]:
    parts = key.split("/")
    subpath = "/".join(parts[1:-1]).lower() if len(parts) > 2 else "(root)"
    top_folder = parts[1].lower() if len(parts) > 2 else "(root)"
    segments = {seg.lower() for seg in parts[1:-1]}
    if segments & PROHIBITED_FOLDER_TOKENS:
        return "prohibited_non_received", subpath
    if subpath in JUNK_RECEIVED_SUBPATHS or top_folder == "junk":
        return "junk_received", subpath
    if top_folder in INBOX_FOLDERS:
        return "inbox", subpath
    if top_folder in CATCHALL_FOLDERS:
        return "catch_all_thread", subpath
    return "filing_received", subpath


def decode_body_payload(msg: email.message.Message) -> tuple[str, bool]:
    """Decode body payload handling quoted-printable, base64, and charsets."""
    cte = (msg.get("Content-Transfer-Encoding") or "").lower().strip()
    charset = msg.get_content_charset() or "utf-8"
    had_qp = cte == "quoted-printable"

    if msg.is_multipart():
        text_parts = []
        html_parts = []
        for part in msg.walk():
            if part.get_content_maintype() == "multipart":
                continue
            ctype = part.get_content_type()
            raw_bytes = part.get_payload(decode=True)
            if isinstance(raw_bytes, bytes):
                p_charset = part.get_content_charset() or charset
                try:
                    txt = raw_bytes.decode(p_charset, errors="replace")
                except LookupError:
                    txt = raw_bytes.decode("latin-1", errors="replace")
            else:
                txt = str(part.get_payload() or "")
            if ctype == "text/plain":
                text_parts.append(txt)
            elif ctype == "text/html":
                html_parts.append(txt)
        body = "\n\n".join(text_parts) if text_parts else "\n\n".join(html_parts)
    else:
        if cte in {"quoted-printable", "base64"}:
            raw_bytes = msg.get_payload(decode=True)
            if isinstance(raw_bytes, bytes):
                try:
                    body = raw_bytes.decode(charset, errors="replace")
                except LookupError:
                    body = raw_bytes.decode("cp1252", errors="replace")
            else:
                body = str(msg.get_payload() or "")
        else:
            payload = msg.get_payload()
            body = payload if isinstance(payload, str) else str(payload)
            # Some Enron forwarded snippets contain embedded QP soft-breaks/codes even when outer CTE is 7bit
            if re.search(r"=\r?\n", body) and re.search(r"=(?:09|20|3D|A0|92|93|94)\b", body):
                try:
                    body = quopri.decodestring(body.encode("latin-1", errors="ignore")).decode("cp1252", errors="replace")
                    had_qp = True
                except Exception:
                    pass

    return clean_control_chars(body), had_qp


def strip_transport_headers_from_body(body: str) -> tuple[str, bool]:
    """
    Remove SMTP/POP3 transport header blocks (e.g. Return-Path:, Received:, X-Mailer:)
    while preserving human forwarded/quoted email headers (From:, To:, Subject:, Date:).
    """
    lines = body.splitlines()
    out_lines: list[str] = []
    in_transport_block = False
    removed_any = False

    for ln in lines:
        stripped = ln.strip()
        lower = stripped.lower()

        if any(lower.startswith(p) for p in TRANSPORT_HEADER_PREFIXES):
            in_transport_block = True
            removed_any = True
            continue

        if in_transport_block:
            # Continuation of folded transport header (indented or header-like Date/From inside SMTP block? No, keep Date/From outside if non-SMTP)
            if ln[:1] in (" ", "\t") and stripped:
                removed_any = True
                continue
            elif stripped == "":
                in_transport_block = False
                continue
            else:
                # Reached normal line or human header
                in_transport_block = False

        out_lines.append(ln)

    cleaned = "\n".join(out_lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, removed_any


def is_english_email(subject: str, body: str) -> tuple[bool, str]:
    text = f"{subject}\n{body[:3000]}"
    if not text.strip():
        return False, "empty"
    non_ascii = sum(1 for c in text if ord(c) > 127)
    ratio = non_ascii / len(text)
    if ratio > 0.10:
        return False, f"high_non_ascii_ratio={ratio:.3f}"
    # Check non-English word dominance only when ASCII letters are substantial
    words = re.findall(r"[a-zA-Z]{2,}", text.lower())
    if len(words) >= 30:
        en_stops = {"the", "and", "to", "of", "in", "is", "for", "you", "that", "on", "with", "this", "be", "are", "from", "at", "have", "we", "will"}
        es_fr_de = {"que", "los", "las", "para", "por", "con", "una", "les", "des", "dans", "pour", "avec", "est", "und", "der", "die", "das", "nicht"}
        en_hits = sum(1 for w in words if w in en_stops)
        foreign_hits = sum(1 for w in words if w in es_fr_de)
        if foreign_hits > max(5, en_hits * 2):
            return False, f"non_english_stopword_dominance (en={en_hits}, foreign={foreign_hits})"
    return True, ""


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    if not INPUT_CSV.exists():
        raise FileNotFoundError(f"Missing {INPUT_CSV}")
    if not OWNER_AUDIT_CSV.exists() or not STAGE1_CLIENT_CSV.exists():
        raise FileNotFoundError("Run Stage 1 audit first (missing reports/audit/*.csv).")

    WORK_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    with open(OWNER_AUDIT_CSV, "r", encoding="utf-8", newline="") as f:
        owner_audit = {r["key"]: r for r in csv.DictReader(f)}

    with open(STAGE1_CLIENT_CSV, "r", encoding="utf-8", newline="") as f:
        client_audit_map = {r["key"]: r for r in csv.DictReader(f)}

    with open(INPUT_CSV, "r", encoding="utf-8", errors="replace", newline="") as f:
        raw_rows = list(csv.DictReader(f))

    parsed_rows: list[dict[str, object]] = []
    intermediate_candidates: list[dict[str, object]] = []
    excluded_rows: list[dict[str, object]] = []
    cleaning_counters = Counter()

    for row in raw_rows:
        key = row["file"]
        raw_msg = row["message"]
        mailbox = key.split("/")[0]
        folder_group, subpath = classify_folder(key)

        fixed_msg, repaired_hdr = repair_broken_headers(raw_msg)
        if repaired_hdr:
            cleaning_counters["broken_headers_repaired"] += 1

        msg = email.message_from_string(fixed_msg, policy=policy.compat32)
        had_mime = bool(RE_MIME_HDR.search(fixed_msg[:3000]))
        if had_mime:
            cleaning_counters["mime_headers_decoded"] += 1

        msg_id = decode_mime_header(msg.get("Message-ID"))
        date_str = decode_mime_header(msg.get("Date"))
        from_raw = decode_mime_header(msg.get("From"))
        to_raw = decode_mime_header(msg.get("To"))
        cc_raw = decode_mime_header(msg.get("Cc"))
        subj = decode_mime_header(msg.get("Subject"))

        from_addr = extract_clean_addresses(from_raw)
        to_addrs = extract_clean_addresses(to_raw)
        cc_addrs = extract_clean_addresses(cc_raw)

        decoded_body, had_qp = decode_body_payload(msg)
        if had_qp:
            cleaning_counters["quoted_printable_or_encoded_bodies_decoded"] += 1

        has_html = bool(RE_HTML_TAG.search(decoded_body))
        if has_html:
            body_text = html_to_text(decoded_body)
            cleaning_counters["html_bodies_converted_to_text"] += 1
        else:
            body_text = decoded_body.strip()

        body_text, stripped_transport = strip_transport_headers_from_body(body_text)
        if stripped_transport:
            cleaning_counters["transport_headers_stripped_from_body"] += 1

        body_text = body_text.replace("\r\n", "\n").replace("\r", "\n").strip()

        parsed_rows.append(
            {
                "key": key,
                "source": SOURCE_NAME,
                "message_id": msg_id,
                "date": date_str,
                "from_address": from_addr,
                "to_addresses": to_addrs,
                "cc_addresses": cc_addrs,
                "subject": subj,
                "body": body_text,
                "has_html": has_html,
                "had_mime_header": had_mime,
                "had_qp_encoding": had_qp,
                "had_broken_header_repair": repaired_hdr,
                "stripped_transport_noise": stripped_transport,
                "folder_group": folder_group,
                "subpath": subpath,
                "mailbox": mailbox,
            }
        )

        # Stage 2 initial exclusions (prohibited folder, owner-authored, empty body, non-English)
        if folder_group == "prohibited_non_received":
            excluded_rows.append(
                {
                    "key": key,
                    "exclusion_stage": "stage2_folder_filter",
                    "exclusion_reason": "prohibited_non_received_folder",
                    "from_address": from_addr,
                    "subject": subj[:120],
                    "details": f"folder_group={folder_group}, subpath={subpath}",
                }
            )
            continue

        if key in owner_audit:
            o = owner_audit[key]
            excluded_rows.append(
                {
                    "key": key,
                    "exclusion_stage": "stage2_owner_sender_filter",
                    "exclusion_reason": f"confirmed_mailbox_owner_sender ({o['owner_status']})",
                    "from_address": from_addr,
                    "subject": subj[:120],
                    "details": o["reason"],
                }
            )
            continue

        if not body_text.strip():
            excluded_rows.append(
                {
                    "key": key,
                    "exclusion_stage": "stage2_empty_body_filter",
                    "exclusion_reason": "empty_body_after_cleaning",
                    "from_address": from_addr,
                    "subject": subj[:120],
                    "details": "Body empty after HTML/transport stripping",
                }
            )
            continue

        eng_ok, eng_reason = is_english_email(subj, body_text)
        if not eng_ok:
            excluded_rows.append(
                {
                    "key": key,
                    "exclusion_stage": "stage2_language_filter",
                    "exclusion_reason": "non_english_email",
                    "from_address": from_addr,
                    "subject": subj[:120],
                    "details": eng_reason,
                }
            )
            continue

        intermediate_candidates.append(
            {
                "key": key,
                "source": SOURCE_NAME,
                "message_id": msg_id,
                "date": date_str,
                "from_address": from_addr,
                "to_addresses": to_addrs,
                "subject": subj,
                "body": body_text,
                "folder_group": folder_group,
                "subpath": subpath,
                "mailbox": mailbox,
            }
        )

    # Investigate normalized-body duplicate groups across the 4,032 non-owner eligible pool
    body_groups: dict[str, list[dict[str, object]]] = defaultdict(list)
    for rec in intermediate_candidates:
        norm_body = " ".join(str(rec["body"]).split())
        b_hash = hashlib.md5(norm_body.encode("utf-8", errors="ignore")).hexdigest()
        rec["_body_hash"] = b_hash
        rec["_norm_len"] = len(norm_body)
        body_groups[b_hash].append(rec)

    duplicate_review_rows: list[dict[str, object]] = []
    exact_dup_keys: set[str] = set()
    dup_note_by_key: dict[str, str] = {}
    dup_type_counts = Counter()

    for b_hash, members in body_groups.items():
        if len(members) == 1:
            continue
        # Prefer inbox over catch_all/filing as canonical record when choosing which copy to keep
        members_sorted = sorted(
            members,
            key=lambda m: (0 if m["folder_group"] == "inbox" else 1, str(m["key"])),
        )
        # Track exact-duplicate signatures (from, subject, date) seen in this body group
        seen_exact: dict[tuple[str, str, str], str] = {}
        canonical = members_sorted[0]
        seen_exact[(str(canonical["from_address"]).lower(), str(canonical["subject"]).lower(), str(canonical["date"]).strip())] = str(canonical["key"])
        dup_note_by_key[str(canonical["key"])] = f"canonical_of_body_group ({len(members_sorted)} copies)"

        for m in members_sorted[1:]:
            sig = (str(m["from_address"]).lower(), str(m["subject"]).lower(), str(m["date"]).strip())
            if sig in seen_exact:
                match_type = "exact_duplicate_same_from_subj_date_body"
                disposition = "excluded_confirmed_exact_duplicate"
                canon_ref = seen_exact[sig]
                exact_dup_keys.add(str(m["key"]))
                excluded_rows.append(
                    {
                        "key": m["key"],
                        "exclusion_stage": "stage2_exact_duplicate_filter",
                        "exclusion_reason": "confirmed_exact_duplicate_email",
                        "from_address": m["from_address"],
                        "subject": str(m["subject"])[:120],
                        "details": f"Exact From+Subject+Date+Body match with {canon_ref}",
                    }
                )
            else:
                seen_exact[sig] = str(m["key"])
                canon_ref = str(canonical["key"])
                if (
                    str(m["from_address"]).lower() == str(canonical["from_address"]).lower()
                    and str(m["subject"]).lower() == str(canonical["subject"]).lower()
                ):
                    match_type = "same_from_subject_body_diff_date"
                    disposition = "retained_non_exact_date_diff"
                elif str(m["subject"]).lower() == str(canonical["subject"]).lower():
                    match_type = "same_subject_body_diff_sender"
                    disposition = "retained_non_exact_sender_diff"
                else:
                    match_type = "same_body_diff_subject"
                    disposition = "retained_distinct_subject"
                dup_note_by_key[str(m["key"])] = f"{match_type} (ref={canon_ref})"

            dup_type_counts[match_type] += 1
            duplicate_review_rows.append(
                {
                    "body_hash": b_hash[:12],
                    "canonical_key": canon_ref,
                    "candidate_key": m["key"],
                    "match_type": match_type,
                    "disposition": disposition,
                    "canonical_from": canonical["from_address"],
                    "candidate_from": m["from_address"],
                    "canonical_date": canonical["date"],
                    "candidate_date": m["date"],
                    "canonical_subject": str(canonical["subject"])[:100],
                    "candidate_subject": str(m["subject"])[:100],
                    "body_char_len": m["_norm_len"],
                }
            )

    # Build cleaned_emails.csv and updated Option-A client_email_audit.csv
    cleaned_rows: list[dict[str, object]] = []
    client_audit_stage2: list[dict[str, object]] = []
    client_flag_counts = Counter()

    for rec in intermediate_candidates:
        key = str(rec["key"])
        if key in exact_dup_keys:
            continue

        c_info = client_audit_map.get(key)
        client_flag = ""
        if c_info:
            ftype = c_info["client_flag_type"]
            if ftype == "external_client_or_customer_candidate":
                client_flag = "needs_client_exclusion_check"
            elif ftype == "internal_or_mixed_client_mention_review":
                client_flag = "internal_or_mixed_mention_review"
            else:
                client_flag = "false_positive_automated_or_junk"
            client_flag_counts[client_flag] += 1
            client_audit_stage2.append(
                {
                    "key": key,
                    "folder_group": rec["folder_group"],
                    "from_address": rec["from_address"],
                    "from_domain": c_info["from_domain"],
                    "subject": str(rec["subject"])[:120],
                    "matched_term": c_info["matched_term"],
                    "client_flag_type": ftype,
                    "review_status": client_flag,
                    "disposition_in_stage2": "retained_for_manual_review",
                }
            )

        cleaned_rows.append(
            {
                "key": key,
                "source": rec["source"],
                "message_id": rec["message_id"],
                "date": rec["date"],
                "from_address": rec["from_address"],
                "to_addresses": rec["to_addresses"],
                "subject": rec["subject"],
                "body": rec["body"],
                "folder_group": rec["folder_group"],
                "subpath": rec["subpath"],
                "mailbox": rec["mailbox"],
                "client_review_flag": client_flag,
                "duplicate_body_note": dup_note_by_key.get(key, ""),
            }
        )

    # Write deliverables
    write_csv(
        WORK_DIR / "parsed_emails.csv",
        [
            "key",
            "source",
            "message_id",
            "date",
            "from_address",
            "to_addresses",
            "cc_addresses",
            "subject",
            "body",
            "has_html",
            "had_mime_header",
            "had_qp_encoding",
            "had_broken_header_repair",
            "stripped_transport_noise",
            "folder_group",
            "subpath",
            "mailbox",
        ],
        parsed_rows,
    )

    write_csv(
        WORK_DIR / "cleaned_emails.csv",
        [
            "key",
            "source",
            "message_id",
            "date",
            "from_address",
            "to_addresses",
            "subject",
            "body",
            "folder_group",
            "subpath",
            "mailbox",
            "client_review_flag",
            "duplicate_body_note",
        ],
        cleaned_rows,
    )

    write_csv(
        REPORT_DIR / "excluded_records_audit.csv",
        ["key", "exclusion_stage", "exclusion_reason", "from_address", "subject", "details"],
        excluded_rows,
    )

    write_csv(
        REPORT_DIR / "client_email_audit.csv",
        [
            "key",
            "folder_group",
            "from_address",
            "from_domain",
            "subject",
            "matched_term",
            "client_flag_type",
            "review_status",
            "disposition_in_stage2",
        ],
        client_audit_stage2,
    )

    write_csv(
        REPORT_DIR / "duplicate_review.csv",
        [
            "body_hash",
            "canonical_key",
            "candidate_key",
            "match_type",
            "disposition",
            "canonical_from",
            "candidate_from",
            "canonical_date",
            "candidate_date",
            "canonical_subject",
            "candidate_subject",
            "body_char_len",
        ],
        duplicate_review_rows,
    )

    excl_stage_counts = Counter(r["exclusion_stage"] for r in excluded_rows)
    eligibility_report = [
        {"step": "01_source_sample_rows", "count": len(raw_rows), "notes": "Unmodified enron_sample_5000.csv"},
        {"step": "02_excluded_prohibited_folders", "count": -excl_stage_counts["stage2_folder_filter"], "notes": "sent, sent_items, _sent_mail, drafts, deleted, trash, outbox"},
        {"step": "03_excluded_owner_authored", "count": -excl_stage_counts["stage2_owner_sender_filter"], "notes": "Confirmed mailbox-owner From addresses"},
        {"step": "04_excluded_empty_body", "count": -excl_stage_counts["stage2_empty_body_filter"], "notes": "Empty body after parsing/cleaning"},
        {"step": "05_excluded_non_english", "count": -excl_stage_counts["stage2_language_filter"], "notes": "Non-English emails"},
        {"step": "06_excluded_confirmed_exact_duplicates", "count": -excl_stage_counts["stage2_exact_duplicate_filter"], "notes": "Identical From + Subject + Date + Body (non-exact body matches retained)"},
        {"step": "07_remaining_eligible_emails", "count": len(cleaned_rows), "notes": f"Includes {client_flag_counts['needs_client_exclusion_check']} Option-A client-check records retained for manual review"},
    ]
    write_csv(REPORT_DIR / "eligibility_report.csv", ["step", "count", "notes"], eligibility_report)

    summary_md = f"""# Stage 2 Summary: Parsing, Cleaning & Eligibility Filtering

## 1. Input & Non-Destructive Handling
- Source dataset: `enron_sample_5000.csv` (**{len(raw_rows)}** rows, unmodified).
- Unique original keys preserved: **{len(parsed_rows)}**.

## 2. Parsing & Cleaning Metrics (All 5,000 Parsed Rows)
- Broken unfolded headers repaired before RFC822 parsing: **{cleaning_counters['broken_headers_repaired']}**
- MIME-encoded headers decoded (`=?...?=`): **{cleaning_counters['mime_headers_decoded']}**
- Quoted-printable / encoded payloads decoded: **{cleaning_counters['quoted_printable_or_encoded_bodies_decoded']}**
- HTML bodies converted to plain text: **{cleaning_counters['html_bodies_converted_to_text']}**
- SMTP/POP3 transport header noise stripped from bodies: **{cleaning_counters['transport_headers_stripped_from_body']}**

## 3. Eligibility Filtering Waterfall
| Step | Count | Notes |
| :--- | ---: | :--- |
| Source sample rows | {len(raw_rows)} | `enron_sample_5000.csv` |
| Prohibited folders excluded | -{excl_stage_counts['stage2_folder_filter']} | `sent`, `sent_items`, `_sent_mail`, `drafts`, `deleted`, `trash`, `outbox` |
| Confirmed owner-authored excluded | -{excl_stage_counts['stage2_owner_sender_filter']} | Mailbox owner in `From:` (received-only rule) |
| Empty bodies excluded | -{excl_stage_counts['stage2_empty_body_filter']} | After HTML & transport stripping |
| Non-English excluded | -{excl_stage_counts['stage2_language_filter']} | ASCII & stopword check |
| Confirmed exact duplicates excluded | -{excl_stage_counts['stage2_exact_duplicate_filter']} | Identical `From` + `Subject` + `Date` + `Body` |
| **Remaining eligible emails** | **{len(cleaned_rows)}** | Stored in `work/stage2/cleaned_emails.csv` |

## 4. Duplicate-Body Investigation (`220` Candidates in Non-Owner Pool)
- `exact_duplicate_same_from_subj_date_body`: **{dup_type_counts['exact_duplicate_same_from_subj_date_body']}** → **Excluded** (`confirmed_exact_duplicate_email`).
- `same_from_subject_body_diff_date`: **{dup_type_counts['same_from_subject_body_diff_date']}** → **Retained** (mass announcements or repeated notices with differing delivery timestamps; logged in `duplicate_review.csv`).
- `same_subject_body_diff_sender`: **{dup_type_counts['same_subject_body_diff_sender']}** → **Retained** (alias/system sender differences; logged in `duplicate_review.csv`).
- `same_body_diff_subject`: **{dup_type_counts['same_body_diff_subject']}** → **Retained** (distinct subjects such as different survey dates or Critical vs Non-Critical notices).

## 5. Option-A Client/Customer Audit (Retained for Manual Review)
- `needs_client_exclusion_check` (external business cues): **{client_flag_counts['needs_client_exclusion_check']}**
- `internal_or_mixed_mention_review`: **{client_flag_counts['internal_or_mixed_mention_review']}**
- `false_positive_automated_or_junk`: **{client_flag_counts['false_positive_automated_or_junk']}**
- All retained in `work/stage2/cleaned_emails.csv` and documented in `reports/stage2/client_email_audit.csv`. No automatic exclusion applied to regulators, counsel, vendors, or partners.
"""
    (REPORT_DIR / "stage2_summary.md").write_text(summary_md, encoding="utf-8")

    print("=== STAGE 2 COMPLETE ===")
    print(f"Parsed emails: {len(parsed_rows)}")
    print(f"Cleaned eligible emails: {len(cleaned_rows)}")
    print(f"Excluded records logged: {len(excluded_rows)} -> {dict(excl_stage_counts)}")
    print(f"Duplicate-body investigation: {dict(dup_type_counts)}")
    print(f"Client audit in eligible pool: {dict(client_flag_counts)}")
    print(f"Cleaning counters: {dict(cleaning_counters)}")


if __name__ == "__main__":
    main()
