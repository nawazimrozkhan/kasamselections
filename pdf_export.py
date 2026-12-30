"""pdf_export.py - DataFrames -> landscape A4 PDF."""
from io import BytesIO
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def _fmt(col, v):
    if pd.isna(v):
        return ""
    if col == "SHARE":
        return f"{v:.1f}%"
    if pd.api.types.is_number(v):
        return f"{v:,.0f}"
    return str(v).replace("₹", "Rs ")


def _table(df, names, width):
    data = [[names.get(c, str(c).title()) for c in df.columns]]
    data += [[_fmt(c, v) for c, v in zip(df.columns, row)] for row in df.itertuples(index=False)]
    total = ["TOTAL"]
    for c in df.columns[1:]:
        total.append(_fmt(c, df[c].sum()) if pd.api.types.is_numeric_dtype(df[c]) else "")
    data.append(total)

    first = width * 0.34
    rest = (width - first) / max(1, len(df.columns) - 1)
    t = Table(data, colWidths=[first] + [rest] * (len(df.columns) - 1), repeatRows=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#C6E0B4")),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#E2EFDA")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
    ]))
    return t


def sheets_to_pdf(sheets: dict, title: str, subtitle: str = "", names: dict = None) -> bytes:
    """{heading: DataFrame} -> PDF bytes, ek ke neeche ek table."""
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4),
                            leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    story = [Paragraph(escape(title), styles["Title"]), Paragraph(escape(subtitle), styles["Normal"])]
    for heading, df in sheets.items():
        if df is None or df.empty:
            continue
        story += [Spacer(1, 10), Paragraph(escape(str(heading)), styles["Heading3"]),
                  _table(df, names or {}, doc.width)]
    doc.build(story)
    return buf.getvalue()
