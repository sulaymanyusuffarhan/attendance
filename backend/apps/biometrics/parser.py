"""
Secure ZKTeco (ZKTime Web 2.0.4.14958 / ZKBioTime / ZKTime.Net) Attendance PDF Validation & Extraction Engine.
Supports:
  1. Ruled grid tables (pdfplumber)
  2. Borderless / horizontal-rule-only coordinate-aligned tables & 2-row split headers (PyMuPDF words)
  3. Both First-In-Last-Out tables AND Raw Punch/Transaction tables (aggregated into First-In / Last-Out)
  4. Flexible dates (YYYY-MM-DD, DD/MM/YYYY, DD-MM-YYYY, YYYY/MM/DD, DD-Mon-YYYY) & embedded datetimes
  5. Group headers by Date, Department, or Employee across multi-page continuations
  6. Scanned PDF OCR fallback via Tesseract (pytesseract image_to_data + line parser)
"""
import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Optional

import fitz  # PyMuPDF
import pandas as pd
import pdfplumber
from django.conf import settings
from PIL import Image


class MaliciousOrInvalidPDFError(ValueError):
    pass


@dataclass
class ParsedReportResult:
    sha256_hash: str
    page_count: int
    extraction_method: str
    period_start: Optional[date]
    period_end: Optional[date]
    rows: list[dict] = field(default_factory=list)
    missing_dates: list[str] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    diagnostic_preview: list[str] = field(default_factory=list)


PDF_DANGEROUS_DICT_BYTES_RE = re.compile(rb"/(?:JavaScript|JS|Launch|RichMedia)(?=[\s(<\[/>])")
PDF_DANGEROUS_DICT_STR_RE = re.compile(r"/(?:JavaScript|JS|Launch|RichMedia)(?=[\s(<\[/>])")
PDF_STREAM_BLOCK_RE = re.compile(rb"stream(?:\r\n|\n).*?(?:\r\n|\n)?endstream", re.DOTALL)

DATE_TOKEN_REGEX = (
    r"(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{4}"
    r"|\d{1,2}[-\s](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*[-\s,]*\d{4}"
    r"|(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\s+\d{1,2},?\s+\d{4})"
)

PERIOD_PATTERNS = [
    re.compile(
        rf"(?:Reporting\s*Period|Report\s*Period|Attendance\s*Period|Period|Date\s*Range|From)\s*[:\-]?\s*({DATE_TOKEN_REGEX})\s*(?:to|until|through|[-~–—])\s*({DATE_TOKEN_REGEX})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?:Start\s*Date)\s*[:\-]?\s*({DATE_TOKEN_REGEX}).*?(?:End\s*Date)\s*[:\-]?\s*({DATE_TOKEN_REGEX})",
        re.IGNORECASE,
    ),
]

DATE_HEADING_PATTERN = re.compile(
    rf"(?:Daily\s*Date|Attendance\s*Date|Att\.?\s*Date|Work\s*Date|Punch\s*Date|Date)\s*[:\-]\s*({DATE_TOKEN_REGEX})",
    re.IGNORECASE,
)

STANDALONE_DATE_LINE_PATTERN = re.compile(
    rf"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)?[,\s\-]*({DATE_TOKEN_REGEX})(?:\s*\([A-Za-z]+\)|\s+[A-Za-z]+day)?$",
    re.IGNORECASE,
)

DEPT_HEADING_PATTERN = re.compile(
    r"^(?:Department|Dept\.?|Department\s*Name)\s*[:\-]\s*(.+?)(?:\s{2,}|$)",
    re.IGNORECASE,
)

EMP_HEADING_PATTERN = re.compile(
    r"(?:Personnel\s*No\.?|Emp(?:loyee)?\s*(?:No\.?|ID|Code)|AC[\-\s]*No\.?|PIN|Badge\s*No\.?)\s*[:\-]\s*([A-Za-z0-9\-]+)",
    re.IGNORECASE,
)

ANY_DATE_SEARCH = re.compile(rf"\b({DATE_TOKEN_REGEX})\b", re.IGNORECASE)

TIME_SEARCH_PATTERN = re.compile(
    r"(?<![\d\-/])([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?(?:\s*([AaPp][Mm]))?(?![\d])"
)

MISSING_TIME_TOKENS = {"-", "--", "---", "—", "NONE", "N/A", "NA", "NULL", "NAN", "ABSENT", ""}

# Flexible single-or-multi-space row regex (handles OCR single spaces, HH:MM:SS, AM/PM, numeric names, optional checkout)
FLEX_LINE_ROW_PATTERN = re.compile(
    rf"^(?:(?P<dept>[A-Za-z][A-Za-z0-9 &.\-/()_]{{1,38}}?)\s+)?"
    rf"(?P<pno>\d{{1,20}})\s+"
    rf"(?P<fname>[A-Za-z0-9_.\-']+(?:\s+[A-Za-z_.\-']+)?)\s+"
    rf"(?:(?P<rdate>{DATE_TOKEN_REGEX})\s+)?"
    rf"(?P<cin>(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s*[AaPp][Mm])?|--+|—|NONE|N/A)\s*"
    rf"(?P<cout>(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s*[AaPp][Mm])?|--+|—|NONE|N/A)?"
    rf"(?:\s+(?P<rest>.*))?$",
    re.IGNORECASE,
)


def parse_flexible_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    s = " ".join(str(raw).strip().split())
    if not s:
        return None

    m = ANY_DATE_SEARCH.search(s)
    token = m.group(1).strip() if m else s
    token_clean = token.replace("Sept ", "Sep ").replace("Sept-", "Sep-").replace("sept ", "Sep ")

    formats = (
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y.%m.%d",
        "%d/%m/%Y",
        "%d-%m-%Y",
        "%d.%m.%Y",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%b %d %Y",
        "%B %d, %Y",
        "%B %d %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(token_clean, fmt).date()
        except ValueError:
            continue
    return None


def parse_flexible_time_and_date(raw: Optional[str]) -> tuple[Optional[time], Optional[date]]:
    """
    Extracts (time, embedded_date) from cells such as:
      - '08:05'
      - '08:05:31'
      - '08:05 AM' / '05:14:09 PM'
      - '2025-10-01 08:05:31'
      - '01/10/2025 17:02'
    """
    if raw is None:
        return None, None
    s = " ".join(str(raw).strip().split())
    if not s or s.upper() in MISSING_TIME_TOKENS:
        return None, None

    embedded_date = parse_flexible_date(s)
    # Remove any matched date substring before searching for HH:MM(:SS) so years/dates don't interfere
    s_for_time = ANY_DATE_SEARCH.sub(" ", s)
    tm = TIME_SEARCH_PATTERN.search(s_for_time)
    if not tm:
        return None, embedded_date

    hh = int(tm.group(1))
    mm_val = int(tm.group(2))
    ss_val = int(tm.group(3) or 0)
    ampm = (tm.group(4) or "").upper()
    if ampm == "PM" and hh < 12:
        hh += 12
    elif ampm == "AM" and hh == 12:
        hh = 0
    if 0 <= hh <= 23 and 0 <= mm_val <= 59 and 0 <= ss_val <= 59:
        return time(hh, mm_val, ss_val), embedded_date
    return None, embedded_date


def parse_flexible_time(raw: Optional[str]) -> Optional[time]:
    t_val, _ = parse_flexible_time_and_date(raw)
    return t_val


def validate_pdf_bytes(pdf_bytes: bytes) -> str:
    """
    Validates file size, PDF header signature, structural integrity, and scans against active malicious PDF payloads.
    Returns SHA-256 hex digest.
    """
    if not pdf_bytes or len(pdf_bytes) < 16:
        raise MaliciousOrInvalidPDFError("Uploaded file is empty or too small to be a valid PDF.")

    max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_MB", 25) * 1024 * 1024
    if len(pdf_bytes) > max_bytes:
        raise MaliciousOrInvalidPDFError(
            f"PDF exceeds maximum permitted size ({settings.MAX_UPLOAD_SIZE_MB} MB)."
        )

    if not pdf_bytes.lstrip()[:5].startswith(b"%PDF-"):
        raise MaliciousOrInvalidPDFError("File does not have a valid %PDF- header signature.")

    # Inspect non-stream PDF dictionary bytes only (never match random '/JS' bytes inside compressed image/font streams)
    non_stream_bytes = PDF_STREAM_BLOCK_RE.sub(b" ", pdf_bytes)
    bad_match = PDF_DANGEROUS_DICT_BYTES_RE.search(non_stream_bytes)
    if bad_match:
        raise MaliciousOrInvalidPDFError(
            f"Security policy violation: PDF contains active executable/script token ({bad_match.group(0).decode('ascii', 'ignore')})."
        )

    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:
        raise MaliciousOrInvalidPDFError(f"Malformed or unreadable PDF document: {exc}") from exc

    try:
        if doc.is_encrypted:
            raise MaliciousOrInvalidPDFError("Password-protected/encrypted PDFs cannot be processed automatically.")
        if doc.page_count == 0:
            raise MaliciousOrInvalidPDFError("PDF document contains zero pages.")
        xref_len = doc.xref_length()
        for xref in range(1, min(xref_len, 5000)):
            try:
                obj_str = doc.xref_object(xref, compressed=False) or ""
            except Exception:
                continue
            if PDF_DANGEROUS_DICT_STR_RE.search(obj_str):
                raise MaliciousOrInvalidPDFError(
                    "Security policy violation: PDF contains embedded script or launch action."
                )
    finally:
        doc.close()

    return hashlib.sha256(pdf_bytes).hexdigest()


def _extract_period_from_text(full_text: str) -> tuple[Optional[date], Optional[date]]:
    for pat in PERIOD_PATTERNS:
        m = pat.search(full_text)
        if m:
            d1 = parse_flexible_date(m.group(1))
            d2 = parse_flexible_date(m.group(2))
            if d1 and d2:
                return (min(d1, d2), max(d1, d2))
    return None, None


def _normalize_header(cell: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]", "", (cell or "").lower())


def _classify_header_cell(norm: str) -> Optional[str]:
    if not norm:
        return None
    if norm in {
        "personnelno",
        "personnelid",
        "personid",
        "personnelnumber",
        "empno",
        "empid",
        "empcode",
        "employeeno",
        "employeeid",
        "employeecode",
        "employeenumber",
        "acno",
        "userid",
        "pin",
        "badgeno",
        "badgenumber",
        "staffno",
        "staffid",
        "idno",
    } or ("personnel" in norm and ("no" in norm or "id" in norm)):
        return "personnel_no"
    if "dept" in norm or "department" in norm or norm in {"section", "unit", "organization", "division"}:
        return "department"
    if norm in {"firstname", "givenname", "forename"}:
        return "first_name"
    if norm in {"lastname", "surname", "familyname"}:
        return "last_name"
    if norm in {"name", "fullname", "employeename", "staffname", "personnelname"}:
        return "full_name"
    if norm in {
        "firstin",
        "firstcheckin",
        "firstpunch",
        "checkin",
        "clockin",
        "timein",
        "intime",
        "starttime",
        "onduty",
        "dutyon",
        "earliest",
        "in",
        "amcheckin",
    }:
        return "first_in"
    if norm in {
        "lastout",
        "lastcheckout",
        "lastpunch",
        "checkout",
        "clockout",
        "timeout",
        "outtime",
        "endtime",
        "offduty",
        "dutyoff",
        "latest",
        "out",
        "pmcheckout",
    }:
        return "last_out"
    if norm in {
        "date",
        "attdate",
        "attendancedate",
        "workdate",
        "punchdate",
        "shiftdate",
        "transdate",
        "dutydate",
    }:
        return "date"
    if norm in {"time", "punchtime", "datetime", "transtime", "verifytime", "checktime", "recordtime"}:
        return "punch_time"
    if norm in {"totaltime", "worktime", "totalhours", "duration", "workedhours", "actualhours", "total"}:
        return "duration"
    if "device" in norm or "terminal" in norm or "reader" in norm or norm in {"sn", "devicename", "areaname"}:
        return "device_id"
    return None


def _detect_col_map_from_rows(rows: list[list[Optional[str]]]) -> tuple[Optional[int], dict[str, int]]:
    """
    Scans up to the first 12 rows of a table to locate single-row OR two-row split headers.
    Returns (last_header_row_index, col_map).
    """
    max_scan = min(len(rows), 12)
    for r_i in range(max_scan):
        row = rows[r_i] or []
        col_map: dict[str, int] = {}
        for c_i, cell in enumerate(row):
            role = _classify_header_cell(_normalize_header(cell))
            if role and role not in col_map:
                col_map[role] = c_i

        has_id_or_time = "personnel_no" in col_map and (
            "first_in" in col_map or "last_out" in col_map or "punch_time" in col_map or "date" in col_map
        )
        if has_id_or_time:
            return r_i, col_map

        # Try combining row r_i + row r_i+1 (handles 2-line split headers like 'Personnel' / 'No.', 'First' / 'In')
        if r_i + 1 < max_scan:
            next_row = rows[r_i + 1] or []
            width = max(len(row), len(next_row))
            merged_map: dict[str, int] = {}
            for c_i in range(width):
                top_txt = (row[c_i] if c_i < len(row) else "") or ""
                bot_txt = (next_row[c_i] if c_i < len(next_row) else "") or ""
                combined_norm = _normalize_header(f"{top_txt} {bot_txt}")
                role = _classify_header_cell(combined_norm) or _classify_header_cell(_normalize_header(top_txt)) or _classify_header_cell(_normalize_header(bot_txt))
                if role and role not in merged_map:
                    merged_map[role] = c_i
            if "personnel_no" in merged_map and (
                "first_in" in merged_map or "last_out" in merged_map or "punch_time" in merged_map or "date" in merged_map
            ):
                return r_i + 1, merged_map

    return None, {}


def _is_probable_personnel_no(val: str) -> bool:
    s = (val or "").strip()
    if not s or len(s) > 24:
        return False
    norm = _normalize_header(s)
    if norm in {"personnelno", "empno", "id", "total", "subtotal", "page", "nan", "none"}:
        return False
    # Must contain at least one digit and not look like a date or HH:MM time
    if not any(ch.isdigit() for ch in s):
        return False
    if ":" in s:
        return False
    if parse_flexible_date(s) is not None and ("-" in s or "/" in s or "." in s):
        return False
    return bool(re.match(r"^[A-Za-z0-9\-_/]+$", s))


def _extract_from_word_coordinates(
    words_per_page: list[list[tuple]],
) -> tuple[list[dict], list[dict]]:
    """
    Coordinate-based column reconstruction from (x0, y0, x1, y1, text) word tuples.
    Works on borderless ZKTeco PDFs, horizontal-rule-only tables, AND OCR word bounding boxes!
    """
    rows_out: list[dict] = []
    raw_punches: list[dict] = []
    warnings: list[dict] = []

    current_date_heading: Optional[date] = None
    current_dept_heading: str = ""
    active_columns: list[tuple[str, float, float]] = []  # (role, center_x, x0)

    for page_idx, page_words in enumerate(words_per_page, start=1):
        if not page_words:
            continue

        # Sort words top-to-bottom, left-to-right and cluster into horizontal lines
        sorted_words = sorted(page_words, key=lambda w: (round(float(w[1]), 1), float(w[0])))
        lines: list[list[tuple]] = []
        for w in sorted_words:
            txt = str(w[4]).strip()
            if not txt:
                continue
            y_mid = (float(w[1]) + float(w[3])) / 2.0
            if not lines:
                lines.append([w])
                continue
            prev_y_mid = sum((float(pw[1]) + float(pw[3])) / 2.0 for pw in lines[-1]) / len(lines[-1])
            line_h = max(float(w[3]) - float(w[1]), 6.0)
            if abs(y_mid - prev_y_mid) <= max(3.8, line_h * 0.55):
                lines[-1].append(w)
            else:
                lines.append([w])

        for ln in lines:
            ln.sort(key=lambda w: float(w[0]))

        # Group horizontally adjacent words inside each line into phrase cells (gap <= 10pt)
        phrase_lines: list[list[tuple[float, float, str]]] = []
        for ln in lines:
            cells: list[tuple[float, float, str]] = []
            for w in ln:
                x0, _, x1, _, txt = float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4]).strip()
                if cells and (x0 - cells[-1][1]) <= 9.5:
                    prev_x0, _, prev_txt = cells[-1]
                    cells[-1] = (prev_x0, max(x1, cells[-1][1]), f"{prev_txt} {txt}")
                else:
                    cells.append((x0, x1, txt))
            phrase_lines.append(cells)

        row_counter = 0
        idx = 0
        while idx < len(phrase_lines):
            cells = phrase_lines[idx]
            line_text = " ".join(c[2] for c in cells).strip()
            if not line_text:
                idx += 1
                continue

            # Check for date or department group banners
            dm = DATE_HEADING_PATTERN.search(line_text) or STANDALONE_DATE_LINE_PATTERN.match(line_text)
            if dm:
                d_val = parse_flexible_date(dm.group(1))
                if d_val:
                    current_date_heading = d_val
                    idx += 1
                    continue

            dept_m = DEPT_HEADING_PATTERN.match(line_text)
            if dept_m and len(cells) <= 3:
                current_dept_heading = " ".join(dept_m.group(1).strip().split())
                idx += 1
                continue

            # Attempt header detection on current line (or merged with next line for 2-row headers)
            detected_cols: list[tuple[str, float, float]] = []
            used_two_lines = False
            for cx0, cx1, ctxt in cells:
                role = _classify_header_cell(_normalize_header(ctxt))
                if role and all(r != role for r, _, _ in detected_cols):
                    detected_cols.append((role, (cx0 + cx1) / 2.0, cx0))

            if not (
                any(r == "personnel_no" for r, _, _ in detected_cols)
                and any(r in {"first_in", "last_out", "punch_time", "date"} for r, _, _ in detected_cols)
            ) and idx + 1 < len(phrase_lines):
                # Try merging vertically aligned header cells across idx and idx + 1
                next_cells = phrase_lines[idx + 1]
                combined_candidates: list[tuple[float, float, str]] = []
                used_next: set[int] = set()
                for cx0, cx1, ctxt in cells:
                    c_mid = (cx0 + cx1) / 2.0
                    best_j = None
                    best_dist = 24.0
                    for j, (nx0, nx1, ntxt) in enumerate(next_cells):
                        n_mid = (nx0 + nx1) / 2.0
                        dist = abs(c_mid - n_mid)
                        if dist < best_dist:
                            best_dist = dist
                            best_j = j
                    if best_j is not None:
                        used_next.add(best_j)
                        nx0, nx1, ntxt = next_cells[best_j]
                        combined_candidates.append((min(cx0, nx0), max(cx1, nx1), f"{ctxt} {ntxt}"))
                    else:
                        combined_candidates.append((cx0, cx1, ctxt))
                for j, (nx0, nx1, ntxt) in enumerate(next_cells):
                    if j not in used_next:
                        combined_candidates.append((nx0, nx1, ntxt))
                combined_candidates.sort(key=lambda item: item[0])

                merged_cols: list[tuple[str, float, float]] = []
                for cx0, cx1, ctxt in combined_candidates:
                    role = _classify_header_cell(_normalize_header(ctxt))
                    if role and all(r != role for r, _, _ in merged_cols):
                        merged_cols.append((role, (cx0 + cx1) / 2.0, cx0))
                if any(r == "personnel_no" for r, _, _ in merged_cols) and any(
                    r in {"first_in", "last_out", "punch_time", "date"} for r, _, _ in merged_cols
                ):
                    detected_cols = merged_cols
                    used_two_lines = True

            if any(r == "personnel_no" for r, _, _ in detected_cols) and any(
                r in {"first_in", "last_out", "punch_time", "date"} for r, _, _ in detected_cols
            ):
                active_columns = sorted(detected_cols, key=lambda c: c[1])
                idx += 2 if used_two_lines else 1
                continue

            # Map row cells to active_columns by nearest horizontal anchor
            if active_columns:
                # Compute midpoint boundaries between adjacent column anchors
                bounds: list[tuple[str, float, float]] = []
                for c_idx, (role, center_x, col_x0) in enumerate(active_columns):
                    left_b = -1e6 if c_idx == 0 else (active_columns[c_idx - 1][1] + center_x) / 2.0
                    right_b = 1e6 if c_idx == len(active_columns) - 1 else (center_x + active_columns[c_idx + 1][1]) / 2.0
                    # Slightly bias boundary toward column left edge for left-aligned text
                    if c_idx > 0:
                        left_b = min(left_b, col_x0 - 4.0)
                    bounds.append((role, left_b, right_b))

                assigned: dict[str, list[str]] = {}
                # Split phrase cells back into fine tokens if a phrase crossed two column anchors
                fine_words = [
                    (float(w[0]), float(w[2]), str(w[4]).strip())
                    for w in lines[idx]
                    if str(w[4]).strip()
                ]
                for wx0, wx1, wtxt in fine_words:
                    w_mid = (wx0 + wx1) / 2.0
                    chosen_role = None
                    for role, lb, rb in bounds:
                        if lb <= w_mid < rb:
                            chosen_role = role
                            break
                    if chosen_role is None:
                        chosen_role = min(active_columns, key=lambda c: abs(c[1] - w_mid))[0]
                    assigned.setdefault(chosen_role, []).append(wtxt)

                pno_val = " ".join(assigned.get("personnel_no", [])).strip()
                if _is_probable_personnel_no(pno_val):
                    dept_val = " ".join(assigned.get("department", [])).strip() or current_dept_heading
                    fname_val = " ".join(
                        assigned.get("first_name", []) or assigned.get("full_name", [])
                    ).strip()
                    date_raw = " ".join(assigned.get("date", [])).strip()
                    cin_raw = " ".join(assigned.get("first_in", [])).strip()
                    cout_raw = " ".join(assigned.get("last_out", [])).strip()
                    ptime_raw = " ".join(assigned.get("punch_time", [])).strip()
                    dev_val = " ".join(assigned.get("device_id", [])).strip()

                    cin_time, cin_date = parse_flexible_time_and_date(cin_raw)
                    cout_time, cout_date = parse_flexible_time_and_date(cout_raw)
                    ptime_val, ptime_date = parse_flexible_time_and_date(ptime_raw)

                    row_date = (
                        parse_flexible_date(date_raw)
                        or cin_date
                        or cout_date
                        or ptime_date
                        or current_date_heading
                    )
                    if row_date is not None:
                        row_counter += 1
                        if "punch_time" in [r for r, _, _ in active_columns] and "first_in" not in [
                            r for r, _, _ in active_columns
                        ]:
                            raw_punches.append(
                                {
                                    "page_number": page_idx,
                                    "row_number": row_counter,
                                    "source_department": dept_val,
                                    "personnel_no": pno_val,
                                    "source_first_name": fname_val,
                                    "attendance_date": row_date,
                                    "punch_time": ptime_val,
                                    "source_device_id": dev_val,
                                }
                            )
                        else:
                            rows_out.append(
                                {
                                    "page_number": page_idx,
                                    "row_number": row_counter,
                                    "source_department": dept_val,
                                    "personnel_no": pno_val,
                                    "source_first_name": fname_val,
                                    "attendance_date": row_date,
                                    "first_check_in": cin_time,
                                    "last_check_out": cout_time,
                                    "source_device_id": dev_val,
                                    "raw_cin": cin_raw,
                                    "raw_cout": cout_raw,
                                }
                            )

            idx += 1

    if not rows_out and raw_punches:
        rows_out = _collapse_raw_punches_to_filo(raw_punches)

    return rows_out, warnings


def _collapse_raw_punches_to_filo(raw_punches: list[dict]) -> list[dict]:
    grouped: dict[tuple[str, date], dict] = {}
    for idx, p in enumerate(raw_punches, start=1):
        key = (p["personnel_no"], p["attendance_date"])
        entry = grouped.get(key)
        if entry is None:
            entry = {
                "page_number": p["page_number"],
                "row_number": idx,
                "source_department": p["source_department"],
                "personnel_no": p["personnel_no"],
                "source_first_name": p["source_first_name"],
                "attendance_date": p["attendance_date"],
                "times": [],
                "source_device_id": p.get("source_device_id", ""),
            }
            grouped[key] = entry
        if p.get("punch_time") is not None:
            entry["times"].append(p["punch_time"])
        if not entry["source_department"] and p.get("source_department"):
            entry["source_department"] = p["source_department"]
        if not entry["source_first_name"] and p.get("source_first_name"):
            entry["source_first_name"] = p["source_first_name"]

    collapsed: list[dict] = []
    for entry in grouped.values():
        times_sorted = sorted(entry["times"])
        cin = times_sorted[0] if times_sorted else None
        cout = times_sorted[-1] if len(times_sorted) >= 2 else (times_sorted[0] if len(times_sorted) == 1 else None)
        collapsed.append(
            {
                "page_number": entry["page_number"],
                "row_number": entry["row_number"],
                "source_department": entry["source_department"],
                "personnel_no": entry["personnel_no"],
                "source_first_name": entry["source_first_name"],
                "attendance_date": entry["attendance_date"],
                "first_check_in": cin,
                "last_check_out": cout,
                "source_device_id": entry["source_device_id"],
                "raw_cin": cin.strftime("%H:%M:%S") if cin else "",
                "raw_cout": cout.strftime("%H:%M:%S") if cout else "",
            }
        )
    return collapsed


def _extract_from_text_lines(page_texts: list[str]) -> list[dict]:
    extracted: list[dict] = []
    current_date_heading: Optional[date] = None
    current_dept_heading: str = ""
    current_emp_pno: str = ""
    current_emp_fname: str = ""

    for page_idx, p_text in enumerate(page_texts, start=1):
        row_counter = 0
        kv_buffer: dict[str, str] = {}
        for raw_line in p_text.splitlines():
            line = " ".join(raw_line.strip().split())
            if not line:
                continue

            dm = DATE_HEADING_PATTERN.search(line) or STANDALONE_DATE_LINE_PATTERN.match(line)
            if dm:
                d_parsed = parse_flexible_date(dm.group(1))
                if d_parsed:
                    current_date_heading = d_parsed
                    continue

            dept_m = DEPT_HEADING_PATTERN.match(line)
            if dept_m and not EMP_HEADING_PATTERN.search(line):
                current_dept_heading = dept_m.group(1).strip()
                continue

            emp_m = EMP_HEADING_PATTERN.search(line)
            if emp_m and not TIME_SEARCH_PATTERN.search(line):
                current_emp_pno = emp_m.group(1).strip()
                fn_m = re.search(r"(?:First\s*Name|Name)\s*[:\-]\s*([A-Za-z0-9_.\-']+)", line, re.IGNORECASE)
                if fn_m:
                    current_emp_fname = fn_m.group(1).strip()
                dp_m = re.search(r"(?:Department|Dept\.?)\s*[:\-]\s*([A-Za-z0-9 &.\-/]+)", line, re.IGNORECASE)
                if dp_m:
                    current_dept_heading = dp_m.group(1).strip()
                continue

            m = FLEX_LINE_ROW_PATTERN.match(line)
            if m and _is_probable_personnel_no(m.group("pno")):
                cin_time, cin_date = parse_flexible_time_and_date(m.group("cin"))
                cout_time, cout_date = parse_flexible_time_and_date(m.group("cout"))
                rdate = (
                    parse_flexible_date(m.group("rdate") or "")
                    or cin_date
                    or cout_date
                    or current_date_heading
                )
                if rdate:
                    row_counter += 1
                    rest = (m.group("rest") or "").strip()
                    dev_match = re.search(r"(ZK-[A-Za-z0-9\-]+)", rest, re.IGNORECASE)
                    extracted.append(
                        {
                            "page_number": page_idx,
                            "row_number": row_counter,
                            "source_department": " ".join((m.group("dept") or current_dept_heading).strip().split()),
                            "personnel_no": m.group("pno").strip(),
                            "source_first_name": m.group("fname").strip(),
                            "attendance_date": rdate,
                            "first_check_in": cin_time,
                            "last_check_out": cout_time,
                            "source_device_id": dev_match.group(1) if dev_match else "",
                            "raw_cin": m.group("cin") or "",
                            "raw_cout": m.group("cout") or "",
                        }
                    )
                    continue

            # Employee-grouped rows: '<date> <cin> <cout>' under an active employee group header
            if current_emp_pno:
                emp_row_m = re.match(
                    rf"^({DATE_TOKEN_REGEX})\s+((?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s*[AaPp][Mm])?|--+|NONE|N/A)(?:\s+((?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?(?:\s*[AaPp][Mm])?|--+|NONE|N/A))?",
                    line,
                    re.IGNORECASE,
                )
                if emp_row_m:
                    rdate = parse_flexible_date(emp_row_m.group(1))
                    if rdate:
                        row_counter += 1
                        extracted.append(
                            {
                                "page_number": page_idx,
                                "row_number": row_counter,
                                "source_department": current_dept_heading,
                                "personnel_no": current_emp_pno,
                                "source_first_name": current_emp_fname,
                                "attendance_date": rdate,
                                "first_check_in": parse_flexible_time(emp_row_m.group(2)),
                                "last_check_out": parse_flexible_time(emp_row_m.group(3)),
                                "source_device_id": "",
                                "raw_cin": emp_row_m.group(2) or "",
                                "raw_cout": emp_row_m.group(3) or "",
                            }
                        )
                        continue

            if ":" in line:
                k, v = line.split(":", 1)
                nk = _normalize_header(k)
                kv_buffer[nk] = v.strip()
                if ("lastcheckout" in nk or "lastout" in nk) and (
                    "personnelno" in kv_buffer or "empno" in kv_buffer
                ):
                    rdate = parse_flexible_date(kv_buffer.get("date")) or current_date_heading
                    if rdate:
                        row_counter += 1
                        cin_str = kv_buffer.get("firstcheckin") or kv_buffer.get("firstin") or ""
                        cout_str = kv_buffer.get("lastcheckout") or kv_buffer.get("lastout") or ""
                        extracted.append(
                            {
                                "page_number": page_idx,
                                "row_number": row_counter,
                                "source_department": kv_buffer.get("department", current_dept_heading),
                                "personnel_no": kv_buffer.get("personnelno") or kv_buffer.get("empno") or "",
                                "source_first_name": kv_buffer.get("firstname") or kv_buffer.get("name") or "",
                                "attendance_date": rdate,
                                "first_check_in": parse_flexible_time(cin_str),
                                "last_check_out": parse_flexible_time(cout_str),
                                "source_device_id": kv_buffer.get("device", ""),
                                "raw_cin": cin_str,
                                "raw_cout": cout_str,
                            }
                        )
                        kv_buffer = {}

    return extracted


def parse_zkteco_pdf_bytes(pdf_bytes: bytes) -> ParsedReportResult:
    sha256_hash = validate_pdf_bytes(pdf_bytes)

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = doc.page_count
    page_texts: list[str] = []
    words_per_page: list[list[tuple]] = []
    for pno in range(page_count):
        page_texts.append(doc[pno].get_text("text") or "")
        words_per_page.append(doc[pno].get_text("words") or [])

    extraction_method = "PDFPLUMBER_PYMUPDF"
    warnings: list[dict] = []
    extracted_rows: list[dict] = []
    raw_punches: list[dict] = []

    # Step 1: Ruled table extraction via pdfplumber (when PDF has explicit cell grid lines)
    if any(t.strip() for t in page_texts):
        try:
            with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
                current_date_heading: Optional[date] = None
                current_dept_heading: str = ""
                remembered_col_map: dict[str, int] = {}
                remembered_col_count: int = 0

                for page_idx, page in enumerate(pdf.pages, start=1):
                    p_text = page_texts[page_idx - 1] if page_idx - 1 < len(page_texts) else ""
                    date_markers: list[tuple[float, date]] = []
                    for w_line in p_text.splitlines():
                        dm = DATE_HEADING_PATTERN.search(w_line) or STANDALONE_DATE_LINE_PATTERN.match(w_line.strip())
                        if dm:
                            parsed_d = parse_flexible_date(dm.group(1))
                            if parsed_d and not date_markers:
                                current_date_heading = parsed_d
                        dept_m = DEPT_HEADING_PATTERN.match(w_line.strip())
                        if dept_m:
                            current_dept_heading = " ".join(dept_m.group(1).strip().split())

                    try:
                        words = page.extract_words(keep_blank_chars=True) or []
                        lines_by_top: dict[int, list[str]] = {}
                        for w in words:
                            top_bucket = int(round(float(w.get("top", 0)) / 4.0) * 4)
                            lines_by_top.setdefault(top_bucket, []).append(w.get("text", ""))
                        for top_val, toks in sorted(lines_by_top.items()):
                            joined = " ".join(toks).strip()
                            dm = DATE_HEADING_PATTERN.search(joined) or STANDALONE_DATE_LINE_PATTERN.match(joined)
                            if dm:
                                parsed_d = parse_flexible_date(dm.group(1))
                                if parsed_d:
                                    date_markers.append((float(top_val), parsed_d))
                    except Exception:
                        pass

                    found_tables = page.find_tables() or []
                    for tbl_obj in found_tables:
                        tbl_top = float(tbl_obj.bbox[1]) if tbl_obj.bbox else 0.0
                        for m_top, m_date in date_markers:
                            if m_top <= tbl_top + 6:
                                current_date_heading = m_date

                        rows = tbl_obj.extract() or []
                        if not rows:
                            continue

                        header_idx, col_map = _detect_col_map_from_rows(rows)
                        start_row_idx = (header_idx + 1) if header_idx is not None else 0
                        if col_map:
                            remembered_col_map = col_map
                            remembered_col_count = len(rows[header_idx]) if header_idx is not None else 0
                        elif remembered_col_map and len(rows[0]) == remembered_col_count:
                            col_map = remembered_col_map
                            start_row_idx = 0
                        else:
                            continue

                        for row_num, r in enumerate(rows[start_row_idx:], start=1):
                            if not r or all(not (c or "").strip() for c in r):
                                continue
                            joined_row = " ".join((c or "").strip() for c in r if c).strip()
                            dm = DATE_HEADING_PATTERN.search(joined_row) or STANDALONE_DATE_LINE_PATTERN.match(joined_row)
                            if dm:
                                parsed_d = parse_flexible_date(dm.group(1))
                                if parsed_d:
                                    current_date_heading = parsed_d
                                continue
                            dept_m = DEPT_HEADING_PATTERN.match(joined_row)
                            if dept_m and sum(1 for c in r if (c or "").strip()) <= 2:
                                current_dept_heading = " ".join(dept_m.group(1).strip().split())
                                continue

                            pno_idx = col_map.get("personnel_no")
                            if pno_idx is None or pno_idx >= len(r):
                                continue
                            pno_val = " ".join((r[pno_idx] or "").strip().split())
                            if not _is_probable_personnel_no(pno_val):
                                continue

                            dept_val = (
                                r[col_map["department"]]
                                if "department" in col_map and col_map["department"] < len(r)
                                else ""
                            ) or current_dept_heading
                            fname_idx = col_map.get("first_name", col_map.get("full_name"))
                            fname_val = (r[fname_idx] if fname_idx is not None and fname_idx < len(r) else "") or ""
                            cin_raw = r[col_map["first_in"]] if "first_in" in col_map and col_map["first_in"] < len(r) else None
                            cout_raw = r[col_map["last_out"]] if "last_out" in col_map and col_map["last_out"] < len(r) else None
                            ptime_raw = r[col_map["punch_time"]] if "punch_time" in col_map and col_map["punch_time"] < len(r) else None
                            dev_val = (r[col_map["device_id"]] if "device_id" in col_map and col_map["device_id"] < len(r) else "") or ""

                            cin_time, cin_date = parse_flexible_time_and_date(cin_raw)
                            cout_time, cout_date = parse_flexible_time_and_date(cout_raw)
                            ptime_val, ptime_date = parse_flexible_time_and_date(ptime_raw)

                            row_date = None
                            if "date" in col_map and col_map["date"] < len(r):
                                row_date = parse_flexible_date(r[col_map["date"]] or "")
                            row_date = row_date or cin_date or cout_date or ptime_date or current_date_heading

                            if row_date is None:
                                warnings.append(
                                    {
                                        "code": "ROW_MISSING_DATE",
                                        "page": page_idx,
                                        "personnel_no": pno_val,
                                        "message": f"Skipped row on page {page_idx} for Personnel No. {pno_val} because no date heading or column was found.",
                                    }
                                )
                                continue

                            if "punch_time" in col_map and "first_in" not in col_map:
                                raw_punches.append(
                                    {
                                        "page_number": page_idx,
                                        "row_number": row_num,
                                        "source_department": " ".join(dept_val.strip().split()),
                                        "personnel_no": pno_val,
                                        "source_first_name": " ".join(fname_val.strip().split()),
                                        "attendance_date": row_date,
                                        "punch_time": ptime_val,
                                        "source_device_id": dev_val.strip(),
                                    }
                                )
                            else:
                                extracted_rows.append(
                                    {
                                        "page_number": page_idx,
                                        "row_number": row_num,
                                        "source_department": " ".join(dept_val.strip().split()),
                                        "personnel_no": pno_val,
                                        "source_first_name": " ".join(fname_val.strip().split()),
                                        "attendance_date": row_date,
                                        "first_check_in": cin_time,
                                        "last_check_out": cout_time,
                                        "source_device_id": dev_val.strip(),
                                        "raw_cin": (cin_raw or "").strip() if cin_raw else "",
                                        "raw_cout": (cout_raw or "").strip() if cout_raw else "",
                                    }
                                )
        except Exception as plumber_exc:
            warnings.append({"code": "PDFPLUMBER_WARNING", "message": str(plumber_exc)})

    if not extracted_rows and raw_punches:
        extracted_rows = _collapse_raw_punches_to_filo(raw_punches)

    # Step 2: Coordinate-clustered word layout extraction (handles borderless / horizontal-rule ZKTeco PDFs)
    if not extracted_rows and any(words_per_page):
        coord_rows, coord_warnings = _extract_from_word_coordinates(words_per_page)
        if coord_rows:
            extracted_rows = coord_rows
            extraction_method = "PYMUPDF_COORDINATE_TABLE"
            warnings.extend(coord_warnings)

    # Step 3: Text line / group-header parser
    if not extracted_rows and any(t.strip() for t in page_texts):
        line_rows = _extract_from_text_lines(page_texts)
        if line_rows:
            extracted_rows = line_rows
            extraction_method = "PYMUPDF_TEXT_LINES"

    # Step 4: Tesseract OCR fallback — triggers for scanned PDFs OR image/garbled-font PDFs where digital text yielded 0 rows
    if not extracted_rows:
        ocr_texts: list[str] = []
        ocr_words_per_page: list[list[tuple]] = []
        try:
            import pytesseract

            extraction_method = "TESSERACT_OCR_FALLBACK"
            for pno in range(page_count):
                pix = doc[pno].get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_str = pytesseract.image_to_string(img) or ""
                ocr_texts.append(ocr_str)
                try:
                    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                    p_words: list[tuple] = []
                    n_items = len(data.get("text", []))
                    for i in range(n_items):
                        txt = (data["text"][i] or "").strip()
                        conf = float(data["conf"][i]) if str(data["conf"][i]).lstrip("-").isdigit() else 0.0
                        if txt and conf >= 15:
                            x0 = float(data["left"][i])
                            y0 = float(data["top"][i])
                            w = float(data["width"][i])
                            h = float(data["height"][i])
                            p_words.append((x0, y0, x0 + w, y0 + h, txt, 0, 0, i))
                    ocr_words_per_page.append(p_words)
                except Exception:
                    ocr_words_per_page.append([])

            if any(ocr_words_per_page):
                ocr_coord_rows, _ = _extract_from_word_coordinates(ocr_words_per_page)
                if ocr_coord_rows:
                    extracted_rows = ocr_coord_rows
            if not extracted_rows and any(t.strip() for t in ocr_texts):
                extracted_rows = _extract_from_text_lines(ocr_texts)
            if any(t.strip() for t in ocr_texts) and all(not t.strip() for t in page_texts):
                page_texts = ocr_texts
        except Exception as ocr_exc:
            warnings.append(
                {
                    "code": "OCR_UNAVAILABLE",
                    "message": f"OCR fallback could not extract rows: {ocr_exc}",
                }
            )

    doc.close()

    full_text = "\n".join(page_texts)
    period_start, period_end = _extract_period_from_text(full_text)

    diagnostic_preview: list[str] = []
    for p_txt in page_texts[:2]:
        for ln in p_txt.splitlines():
            cleaned = " ".join(ln.strip().split())
            if cleaned and len(diagnostic_preview) < 8:
                diagnostic_preview.append(cleaned[:140])

    # Step 5: Pandas deterministic normalization, period inference, missing-date & duplicate detection
    missing_dates: list[str] = []
    if extracted_rows:
        df = pd.DataFrame(extracted_rows)
        min_date = df["attendance_date"].min()
        max_date = df["attendance_date"].max()
        if period_start is None:
            period_start = min_date
        if period_end is None:
            period_end = max_date

        df["is_duplicate"] = df.duplicated(subset=["personnel_no", "attendance_date"], keep="first")

        if period_start and period_end and period_end >= period_start:
            observed_dates = set(df["attendance_date"].unique())
            cursor = period_start
            while cursor <= period_end:
                if cursor.weekday() < 5 and cursor not in observed_dates:
                    missing_dates.append(cursor.isoformat())
                cursor += timedelta(days=1)

        extracted_rows = df.to_dict(orient="records")

    return ParsedReportResult(
        sha256_hash=sha256_hash,
        page_count=page_count,
        extraction_method=extraction_method,
        period_start=period_start,
        period_end=period_end,
        rows=extracted_rows,
        missing_dates=missing_dates,
        warnings=warnings,
        diagnostic_preview=diagnostic_preview,
    )
