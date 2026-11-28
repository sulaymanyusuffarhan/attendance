"""
Secure ZKTeco (ZKTime Web 2.0.4.14958) First-In-Last-Out PDF Validation & Extraction Engine.
Uses pdfplumber, PyMuPDF (fitz), pytesseract OCR fallback, and pandas normalization.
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


SUSPICIOUS_PDF_TOKENS = (b"/JavaScript", b"/JS", b"/Launch", b"/RichMedia")

PERIOD_PATTERNS = [
    re.compile(
        r"(?:Reporting\s*Period|Period|Date\s*Range)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})\s*(?:to|[-~])\s*(\d{4}-\d{2}-\d{2})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:Start\s*Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}).*?(?:End\s*Date)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:Reporting\s*Period|Period)\s*[:\-]?\s*(\d{2}/\d{2}/\d{4})\s*(?:to|[-~])\s*(\d{2}/\d{2}/\d{4})",
        re.IGNORECASE,
    ),
]

DATE_HEADING_PATTERN = re.compile(
    r"(?:Daily\s*Date|Attendance\s*Date|Date)\s*[:\-]\s*(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})",
    re.IGNORECASE,
)

ISO_DATE_PATTERN = re.compile(r"^(\d{4}-\d{2}-\d{2}|\d{2}/\d{2}/\d{4})$")
TIME_PATTERN = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::([0-5]\d))?$")

LINE_ROW_PATTERN = re.compile(
    r"^(?P<dept>[A-Z0-9 &.\-/]+?)\s{2,}(?P<pno>\d{3,20})\s+(?P<fname>\S+)\s+"
    r"(?:(?P<rdate>\d{4}-\d{2}-\d{2})\s+)?"
    r"(?P<cin>(?:[01]?\d|2[0-3]):[0-5]\d|--|-|NONE|N/A)\s+"
    r"(?P<cout>(?:[01]?\d|2[0-3]):[0-5]\d|--|-|NONE|N/A)"
    r"(?:\s+(?P<dev>ZK-[A-Z0-9\-]+))?$",
    re.IGNORECASE,
)


def parse_flexible_date(raw: str) -> Optional[date]:
    s = (raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


def parse_flexible_time(raw: Optional[str]) -> Optional[time]:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s or s.upper() in {"-", "--", "---", "NONE", "N/A", "NULL", "NAN"}:
        return None
    m = TIME_PATTERN.match(s)
    if not m:
        return None
    return time(int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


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

    for token in SUSPICIOUS_PDF_TOKENS:
        if token in pdf_bytes:
            raise MaliciousOrInvalidPDFError(
                f"Security policy violation: PDF contains active executable/script token ({token.decode('ascii', 'ignore')})."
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
        # Inspect xref objects for embedded scripts/launch actions
        xref_len = doc.xref_length()
        for xref in range(1, min(xref_len, 5000)):
            try:
                obj_str = doc.xref_object(xref, compressed=False) or ""
            except Exception:
                continue
            if any(flag in obj_str for flag in ("/JavaScript", "/JS", "/Launch")):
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


def parse_zkteco_pdf_bytes(pdf_bytes: bytes) -> ParsedReportResult:
    sha256_hash = validate_pdf_bytes(pdf_bytes)

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_count = doc.page_count
    page_texts: list[str] = []
    for pno in range(page_count):
        page_texts.append(doc[pno].get_text("text") or "")

    extraction_method = "PDFPLUMBER_PYMUPDF"
    warnings: list[dict] = []

    # OCR fallback for scanned PDFs with no embedded text layer
    if all(not t.strip() for t in page_texts):
        extraction_method = "TESSERACT_OCR_FALLBACK"
        ocr_texts = []
        try:
            import pytesseract

            for pno in range(page_count):
                pix = doc[pno].get_pixmap(dpi=200)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_texts.append(pytesseract.image_to_string(img) or "")
            page_texts = ocr_texts
        except Exception as ocr_exc:
            warnings.append(
                {
                    "code": "OCR_UNAVAILABLE",
                    "message": f"Scanned PDF detected with no text layer and OCR fallback failed: {ocr_exc}",
                }
            )
    doc.close()

    full_text = "\n".join(page_texts)
    period_start, period_end = _extract_period_from_text(full_text)

    extracted_rows: list[dict] = []

    # Step 1: Structured table extraction via pdfplumber
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        current_date_heading: Optional[date] = None
        for page_idx, page in enumerate(pdf.pages, start=1):
            p_text = page_texts[page_idx - 1] if page_idx - 1 < len(page_texts) else ""
            # Collect date headings appearing on the page in vertical order
            date_markers: list[tuple[float, date]] = []
            try:
                words = page.extract_words(keep_blank_chars=True) or []
                lines_by_top: dict[int, list[str]] = {}
                for w in words:
                    top_bucket = int(round(float(w.get("top", 0)) / 4.0) * 4)
                    lines_by_top.setdefault(top_bucket, []).append(w.get("text", ""))
                for top_val, toks in sorted(lines_by_top.items()):
                    joined = " ".join(toks)
                    dm = DATE_HEADING_PATTERN.search(joined)
                    if dm:
                        parsed_d = parse_flexible_date(dm.group(1))
                        if parsed_d:
                            date_markers.append((float(top_val), parsed_d))
            except Exception:
                pass

            if not date_markers:
                for dm in DATE_HEADING_PATTERN.finditer(p_text):
                    parsed_d = parse_flexible_date(dm.group(1))
                    if parsed_d:
                        current_date_heading = parsed_d

            found_tables = page.find_tables() or []
            for tbl_obj in found_tables:
                tbl_top = float(tbl_obj.bbox[1]) if tbl_obj.bbox else 0.0
                for m_top, m_date in date_markers:
                    if m_top <= tbl_top + 6:
                        current_date_heading = m_date

                rows = tbl_obj.extract() or []
                if len(rows) < 2:
                    continue

                header_idx = None
                col_map: dict[str, int] = {}
                for r_i, candidate in enumerate(rows[:4]):
                    norm_cells = [_normalize_header(c) for c in candidate]
                    if any("personnel" in c or c in {"empno", "id", "acno"} for c in norm_cells):
                        header_idx = r_i
                        for c_i, nc in enumerate(norm_cells):
                            if "dept" in nc or "department" in nc:
                                col_map["department"] = c_i
                            elif "personnel" in nc or nc in {"empno", "acno", "employeeno"}:
                                col_map["personnel_no"] = c_i
                            elif "firstname" in nc or nc == "name":
                                col_map["first_name"] = c_i
                            elif "date" in nc:
                                col_map["date"] = c_i
                            elif "firstin" in nc or "firstcheckin" in nc or nc == "checkin" or nc == "in":
                                col_map["first_in"] = c_i
                            elif "lastout" in nc or "lastcheckout" in nc or nc == "checkout" or nc == "out":
                                col_map["last_out"] = c_i
                            elif "device" in nc or "terminal" in nc:
                                col_map["device_id"] = c_i
                        break

                if header_idx is None or "personnel_no" not in col_map:
                    continue

                for row_num, r in enumerate(rows[header_idx + 1 :], start=1):
                    if not r or all(not (c or "").strip() for c in r):
                        continue
                    joined_row = " ".join((c or "").strip() for c in r if c)
                    dm = DATE_HEADING_PATTERN.search(joined_row)
                    if dm:
                        parsed_d = parse_flexible_date(dm.group(1))
                        if parsed_d:
                            current_date_heading = parsed_d
                        continue

                    pno_val = (r[col_map["personnel_no"]] or "").strip()
                    if not pno_val or _normalize_header(pno_val).startswith("personnel"):
                        continue

                    row_date = None
                    if "date" in col_map and col_map["date"] < len(r):
                        row_date = parse_flexible_date(r[col_map["date"]] or "")
                    if row_date is None:
                        row_date = current_date_heading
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

                    dept_val = (r[col_map["department"]] if "department" in col_map and col_map["department"] < len(r) else "") or ""
                    fname_val = (r[col_map["first_name"]] if "first_name" in col_map and col_map["first_name"] < len(r) else "") or ""
                    cin_raw = r[col_map["first_in"]] if "first_in" in col_map and col_map["first_in"] < len(r) else None
                    cout_raw = r[col_map["last_out"]] if "last_out" in col_map and col_map["last_out"] < len(r) else None
                    dev_val = (r[col_map["device_id"]] if "device_id" in col_map and col_map["device_id"] < len(r) else "") or ""

                    extracted_rows.append(
                        {
                            "page_number": page_idx,
                            "row_number": row_num,
                            "source_department": " ".join(dept_val.strip().split()),
                            "personnel_no": pno_val.strip(),
                            "source_first_name": " ".join(fname_val.strip().split()),
                            "attendance_date": row_date,
                            "first_check_in": parse_flexible_time(cin_raw),
                            "last_check_out": parse_flexible_time(cout_raw),
                            "source_device_id": dev_val.strip(),
                            "raw_cin": (cin_raw or "").strip() if cin_raw else "",
                            "raw_cout": (cout_raw or "").strip() if cout_raw else "",
                        }
                    )

    # Step 2: Fallback text/line block parser (handles text-positioned or OCR ZKTeco reports without grid lines)
    if not extracted_rows:
        current_date_heading = None
        for page_idx, p_text in enumerate(page_texts, start=1):
            row_counter = 0
            # Also support key-value block format (Department: X / Personnel No.: Y / ...)
            kv_buffer: dict[str, str] = {}
            for raw_line in p_text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                dm = DATE_HEADING_PATTERN.search(line)
                if dm:
                    d_parsed = parse_flexible_date(dm.group(1))
                    if d_parsed:
                        current_date_heading = d_parsed
                    continue

                m = LINE_ROW_PATTERN.match(line)
                if m:
                    row_counter += 1
                    rdate = parse_flexible_date(m.group("rdate") or "") or current_date_heading
                    if rdate:
                        extracted_rows.append(
                            {
                                "page_number": page_idx,
                                "row_number": row_counter,
                                "source_department": " ".join(m.group("dept").strip().split()),
                                "personnel_no": m.group("pno").strip(),
                                "source_first_name": m.group("fname").strip(),
                                "attendance_date": rdate,
                                "first_check_in": parse_flexible_time(m.group("cin")),
                                "last_check_out": parse_flexible_time(m.group("cout")),
                                "source_device_id": (m.group("dev") or "").strip(),
                                "raw_cin": m.group("cin"),
                                "raw_cout": m.group("cout"),
                            }
                        )
                    continue

                if ":" in line:
                    k, v = line.split(":", 1)
                    nk = _normalize_header(k)
                    kv_buffer[nk] = v.strip()
                    if "lastcheckout" in nk and "personnelno" in kv_buffer and current_date_heading:
                        row_counter += 1
                        extracted_rows.append(
                            {
                                "page_number": page_idx,
                                "row_number": row_counter,
                                "source_department": kv_buffer.get("department", ""),
                                "personnel_no": kv_buffer.get("personnelno", ""),
                                "source_first_name": kv_buffer.get("firstname", ""),
                                "attendance_date": current_date_heading,
                                "first_check_in": parse_flexible_time(kv_buffer.get("firstcheckin")),
                                "last_check_out": parse_flexible_time(kv_buffer.get("lastcheckout")),
                                "source_device_id": kv_buffer.get("device", ""),
                                "raw_cin": kv_buffer.get("firstcheckin", ""),
                                "raw_cout": kv_buffer.get("lastcheckout", ""),
                            }
                        )
                        kv_buffer = {}

    # Step 3: Pandas deterministic normalization, period inference, missing-date & duplicate detection
    missing_dates: list[str] = []
    if extracted_rows:
        df = pd.DataFrame(extracted_rows)
        min_date = df["attendance_date"].min()
        max_date = df["attendance_date"].max()
        if period_start is None:
            period_start = min_date
        if period_end is None:
            period_end = max_date

        # Mark duplicate (personnel_no, attendance_date) rows
        df["is_duplicate"] = df.duplicated(subset=["personnel_no", "attendance_date"], keep="first")

        # Identify missing calendar dates inside reporting period
        if period_start and period_end and period_end >= period_start:
            observed_dates = set(df["attendance_date"].unique())
            cursor = period_start
            while cursor <= period_end:
                # Weekdays missing all biometric rows across entire institution are flagged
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
    )
