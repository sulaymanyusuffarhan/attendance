"""
Generates an authentic anonymized ZKTeco (ZKTime Web 2.0.4.14958) FIRST IN LAST OUT
combined monthly PDF report (Mikocheni & Tazara) for local development and testing.
"""
from datetime import date, timedelta
from io import BytesIO
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def build_sample_zkteco_pdf_bytes(
    period_start: date = date(2026, 11, 2),
    period_end: date = date(2026, 11, 13),
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
    )
    styles = getSampleStyleSheet()
    hdr_style = ParagraphStyle(
        "ZKHdr",
        parent=styles["Heading2"],
        fontSize=12,
        textColor=colors.HexColor("#111827"),
        spaceAfter=2,
    )
    meta_style = ParagraphStyle(
        "ZKMeta",
        parent=styles["Normal"],
        fontSize=8.5,
        textColor=colors.HexColor("#374151"),
        spaceAfter=4,
    )
    date_style = ParagraphStyle(
        "ZKDate",
        parent=styles["Heading4"],
        fontSize=9.5,
        textColor=colors.HexColor("#0B3D91"),
        spaceBefore=6,
        spaceAfter=3,
    )

    elements = [
        Paragraph("ZKTime Web 2.0.4.14958 — FIRST IN LAST OUT REPORT", hdr_style),
        Paragraph(
            f"Institution: TANZANIA BROADCASTING CORPORATION (MIKOCHENI & TAZARA COMBINED)<br/>"
            f"Reporting Period: {period_start.isoformat()} to {period_end.isoformat()}",
            meta_style,
        ),
        Spacer(1, 3 * mm),
    ]

    # Realistic anonymized TBC personnel profiles across Mikocheni & Tazara
    # Note: First Name intentionally includes numeric IDs like '15' per TBC ZKTeco reality!
    daily_templates = [
        # (dept, pno, fname, device, pattern)
        ("ICT SERVICES", "000000001", "Baraka", "ZK-MIK-01", "NORMAL_ONTIME"),
        ("HR & ADMIN", "000000002", "Neema", "ZK-MIK-01", "NORMAL_ONTIME"),
        ("TRANSMISSION", "000000003", "Juma", "ZK-MIK-02", "DIRECTOR_ONTIME"),
        ("ICT SERVICES", "000000004", "Halima", "ZK-MIK-01", "NORMAL_ONTIME"),
        ("ICT SERVICES", "000000005", "Kelvin", "ZK-MIK-01", "MORNING_SHIFT"),
        ("TRANSMISSION", "000000006", "Zawadi", "ZK-MIK-02", "OVERNIGHT_SHIFT"),
        ("STUDIO SERVICES", "000000007", "Omary", "ZK-MIK-02", "AFTERNOON_SHIFT"),
        ("NEWS & C. AFFAIRS", "000000008", "Rehema", "ZK-MIK-01", "OFFICIAL_DUTY_MIDWEEK"),
        ("RADIO SERVICES", "000000009", "Daudi", "ZK-TAZ-01", "TAZARA_NORMAL"),
        ("RADIO SERVICES", "000000010", "Salma", "ZK-TAZ-01", "IDENTICAL_SOME_DAYS"),
        ("MARKETING", "000000011", "Godfrey", "ZK-TAZ-02", "LATE_ARRIVALS"),
        ("FINANCE", "000000012", "Upendo", "ZK-MIK-01", "APPROVED_LEAVE_WEEK1"),
        ("LIBRARY", "000000015", "15", "ZK-TAZ-01", "PROMPT_EXAMPLE_LATE"),
    ]

    cursor = period_start
    day_index = 0
    while cursor <= period_end:
        # Skip intentionally 2026-11-11 to exercise missing-weekday reporting date detection if desired,
        # OR include weekdays + weekend shift workers! Let's include weekend shift rows too!
        rows = [["Department", "Personnel No.", "First Name", "First Check In", "Last Check Out", "Device"]]

        for dept, pno, fname, dev, pat in daily_templates:
            wd = cursor.weekday()
            cin, cout = None, None

            if pat in {"NORMAL_ONTIME", "DIRECTOR_ONTIME", "TAZARA_NORMAL"}:
                if wd < 5:
                    cin = f"07:{42 + (day_index % 12):02d}"
                    cout = f"17:{5 + (day_index % 20):02d}"
            elif pat == "MORNING_SHIFT":
                if wd != 6:
                    cin = "05:54"
                    cout = "14:06"
            elif pat == "AFTERNOON_SHIFT":
                if wd != 5:
                    cin = "13:55"
                    cout = "23:04"
            elif pat == "OVERNIGHT_SHIFT":
                # Works Mon-Thu nights (22:02 in, next morning 06:04 out)
                if wd in {0, 1, 2, 3}:
                    if wd == 0:
                        cin, cout = "22:02", "--"
                    else:
                        # Has morning checkout from previous night (06:04) AND evening check-in (22:01)
                        cin, cout = "06:04", "22:01"
                elif wd == 4:
                    # Friday morning exit from Thursday night shift!
                    cin, cout = "06:05", "06:05"
            elif pat == "OFFICIAL_DUTY_MIDWEEK":
                # On Outside Broadcasting assignment 2026-11-04 to 2026-11-06 (no office scan those days)
                if wd < 5 and not (date(2026, 11, 4) <= cursor <= date(2026, 11, 6)):
                    cin, cout = "07:50", "17:12"
            elif pat == "IDENTICAL_SOME_DAYS":
                if wd < 5:
                    if cursor in {date(2026, 11, 3), date(2026, 11, 9)}:
                        cin, cout = "07:31", "07:31"
                    elif cursor == date(2026, 11, 5):
                        cin, cout = "08:15", "08:15"
                    elif cursor == date(2026, 11, 10):
                        cin, cout = "07:55", "--"  # Missing check-out
                    else:
                        cin, cout = "07:49", "17:08"
            elif pat == "LATE_ARRIVALS":
                if wd < 5:
                    cin = "08:42" if wd in {0, 2, 4} else "07:56"
                    cout = "16:25" if wd == 4 else "17:10"
            elif pat == "APPROVED_LEAVE_WEEK1":
                # Annual leave 2026-11-02 to 2026-11-06; returns 2026-11-09
                if wd < 5 and cursor >= date(2026, 11, 9):
                    cin, cout = "07:48", "17:05"
            elif pat == "PROMPT_EXAMPLE_LATE":
                if wd < 5:
                    cin, cout = "09:19", "17:39"

            if cin or cout:
                rows.append([dept, pno, fname, cin or "--", cout or "--", dev])

        # Add one unmapped personnel & unknown department row on first Monday for realistic verification testing
        if cursor == period_start:
            rows.append(["EXTERNAL ARCHIVES", "000000999", "999", "08:05", "17:02", ""])

        if len(rows) > 1:
            elements.append(Paragraph(f"Date: {cursor.isoformat()} ({cursor.strftime('%A')})", date_style))
            tbl = Table(rows, colWidths=[42 * mm, 30 * mm, 26 * mm, 28 * mm, 28 * mm, 26 * mm], repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                        ("PADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            elements.append(tbl)
            if day_index % 4 == 3 and cursor < period_end:
                elements.append(PageBreak())

        cursor += timedelta(days=1)
        day_index += 1

    doc.build(elements)
    return buf.getvalue()


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "zkteco_filo_november_2026.pdf"
    target.write_bytes(build_sample_zkteco_pdf_bytes())
    print(f"Generated sample ZKTeco PDF: {target} ({target.stat().st_size} bytes)")
