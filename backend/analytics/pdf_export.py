"""
Spec-compliant pure-Python PDF 1.4 forensic report generator.
Produces real, multi-page PDF documents readable by Adobe Acrobat, Chrome, Safari, and Preview
with zero external library dependencies.
"""
from typing import List, Dict, Any


def _escape_pdf_text(text: str) -> str:
    safe = (
        str(text or "")
        .encode("latin-1", errors="replace")
        .decode("latin-1")
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
    )
    return safe


def _wrap_line(text: str, width: int = 92) -> List[str]:
    words = str(text or "").split()
    if not words:
        return [""]
    lines = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    lines.append(current)
    return lines


def build_report_pdf(report: Dict[str, Any], alerts: List[Dict[str, Any]]) -> bytes:
    """
    Renders a structured forensic report PDF containing title, summary KPIs,
    executive overview, and paginated incident table rows.
    """
    page_w, page_h = 612, 792  # US Letter points
    margin_x = 42
    top_y = page_h - 46
    bottom_y = 48

    pages_ops: List[List[str]] = [[]]

    def current_ops() -> List[str]:
        return pages_ops[-1]

    def draw_text(x: float, y: float, text: str, font: str = "F1", size: int = 10, rgb=(0.12, 0.14, 0.18)):
        r, g, b = rgb
        current_ops().append(
            f"BT /{font} {size} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.1f} {y:.1f} Tm ({_escape_pdf_text(text)}) Tj ET"
        )

    def draw_rect(x: float, y: float, w: float, h: float, fill_rgb):
        r, g, b = fill_rgb
        current_ops().append(f"{r:.3f} {g:.3f} {b:.3f} rg {x:.1f} {y:.1f} {w:.1f} {h:.1f} re f")

    def new_page():
        pages_ops.append([])
        draw_rect(0, page_h - 26, page_w, 26, (0.04, 0.08, 0.16))
        draw_text(margin_x, page_h - 17, "TRINETRA AI SURVEILLANCE  |  FORENSIC REPORT (CONTINUED)", "F2", 8, (0.0, 0.85, 1.0))

    # Page 1 Header Banner
    draw_rect(0, page_h - 74, page_w, 74, (0.04, 0.08, 0.16))
    draw_text(margin_x, page_h - 32, "TRINETRA AI SURVEILLANCE", "F2", 16, (0.0, 0.88, 1.0))
    draw_text(margin_x, page_h - 50, report.get("title", "Surveillance Incident Report"), "F2", 11, (0.95, 0.97, 1.0))
    draw_text(
        margin_x,
        page_h - 65,
        f"Report ID: {report.get('id', 'N/A')}   |   Type: {report.get('type', 'Audit')}   |   Generated: {report.get('generatedDate', '')}",
        "F1",
        8,
        (0.72, 0.78, 0.88),
    )

    y = top_y - 46

    # KPI Summary Boxes
    kpis = [
        ("TOTAL INCIDENTS", str(report.get("totalIncidents", len(alerts)))),
        ("CRITICAL EVENTS", str(report.get("criticalEvents", 0))),
        ("AVG RISK SCORE", f"{report.get('avgRiskScore', 0)} / 100"),
        ("TIMEFRAME", str(report.get("timeframe", "All"))),
    ]
    box_w = (page_w - 2 * margin_x - 30) / 4
    for idx, (label, val) in enumerate(kpis):
        bx = margin_x + idx * (box_w + 10)
        draw_rect(bx, y - 40, box_w, 42, (0.94, 0.96, 0.99))
        draw_text(bx + 8, y - 14, label, "F2", 7, (0.35, 0.42, 0.52))
        draw_text(bx + 8, y - 31, val[:18], "F2", 11, (0.06, 0.12, 0.24))
    y -= 58

    # Executive Summary
    draw_text(margin_x, y, "EXECUTIVE OVERVIEW", "F2", 10, (0.06, 0.12, 0.24))
    y -= 14
    for line in _wrap_line(report.get("summaryText", ""), width=96):
        draw_text(margin_x, y, line, "F1", 9, (0.20, 0.24, 0.30))
        y -= 12

    y -= 8
    draw_text(margin_x, y, f"AUTHOR: {report.get('author', 'Operator')}", "F1", 8, (0.40, 0.46, 0.54))
    y -= 20

    # Incidents Table Header
    def draw_table_header(yy: float) -> float:
        draw_rect(margin_x, yy - 16, page_w - 2 * margin_x, 18, (0.08, 0.15, 0.28))
        draw_text(margin_x + 4, yy - 11, "ID", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 68, yy - 11, "CAMERA", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 118, yy - 11, "BEHAVIOR", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 262, yy - 11, "SEVERITY", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 318, yy - 11, "RISK", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 350, yy - 11, "STATUS", "F2", 7, (1, 1, 1))
        draw_text(margin_x + 422, yy - 11, "TIMESTAMP", "F2", 7, (1, 1, 1))
        return yy - 24

    y = draw_table_header(y)

    if not alerts:
        draw_text(margin_x + 4, y, "No incident records found for this report.", "F1", 9, (0.45, 0.48, 0.55))
        y -= 16
    else:
        for row_idx, a in enumerate(alerts[:200]):
            if y < bottom_y + 18:
                new_page()
                y = draw_table_header(top_y - 10)
            if row_idx % 2 == 0:
                draw_rect(margin_x, y - 4, page_w - 2 * margin_x, 14, (0.96, 0.98, 1.0))
            sev = str(a.get("severity", ""))
            sev_rgb = (0.78, 0.12, 0.12) if sev == "CRITICAL" else (0.78, 0.35, 0.05) if sev == "HIGH" else (0.18, 0.24, 0.32)
            draw_text(margin_x + 4, y, str(a.get("id", ""))[:11], "F1", 7)
            draw_text(margin_x + 68, y, str(a.get("camera", ""))[:9], "F1", 7)
            draw_text(margin_x + 118, y, str(a.get("behavior", ""))[:30], "F1", 7)
            draw_text(margin_x + 262, y, sev[:10], "F2", 7, sev_rgb)
            draw_text(margin_x + 318, y, str(a.get("riskScore", "")), "F1", 7)
            draw_text(margin_x + 350, y, str(a.get("status", ""))[:12], "F1", 7)
            draw_text(margin_x + 422, y, str(a.get("timestamp", ""))[:19], "F1", 7)
            y -= 14

        if len(alerts) > 200:
            y -= 6
            draw_text(margin_x + 4, y, f"... {len(alerts) - 200} additional incidents omitted from PDF summary (export CSV/JSON for full dataset).", "F1", 7, (0.4, 0.45, 0.52))

    # Footer on every page
    total_pages = len(pages_ops)
    for i, ops in enumerate(pages_ops, start=1):
        ops.append(
            f"BT /F1 7 Tf 0.450 0.500 0.580 rg 1 0 0 1 {margin_x} 24 Tm "
            f"({_escape_pdf_text(f'TRINETRA AI Forensic Audit  |  Page {i} of {total_pages}')}) Tj ET"
        )

    # Assemble PDF 1.4 objects
    objects: List[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder
    pages_id = add_obj(b"")    # placeholder
    f1_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    page_ids = []
    for ops in pages_ops:
        stream_data = "\n".join(ops).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream"
        )
        page_id = add_obj(
            (
                f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {page_w} {page_h}] "
                f"/Resources << /Font << /F1 {f1_id} 0 R /F2 {f2_id} 0 R >> >> "
                f"/Contents {content_id} 0 R >>"
            ).encode("ascii")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("ascii")
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj_num, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        out.extend(body)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    out.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(out)
