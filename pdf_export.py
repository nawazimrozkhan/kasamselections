"""pdf_export.py - DataFrames -> landscape A4 PDF."""
from io import BytesIO
from xml.sax.saxutils import escape

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


PCT = {"SHARE", "GROWTH", "ST", "SP", "AGED_PCT", "RATIO"}
NO_TOTAL = {"#", "RSP", "MRP", "GROWTH", "ST", "SP", "AGED_PCT", "RATIO", "COVER", "AVG_AGE"}  # inka jod matlab nahi
HIDE = ["AGEQTY", "AGEDAYS"]  # sirf calculation ke columns
MAX_ROWS = 1000
NAMES = {"P_QTY": "Purchase qty", "P_VAL": "Purchase value", "D_QTY": "Dispatch qty", "D_VAL": "Dispatch value",
         "S_QTY": "Sold qty", "S_VAL": "Sale value", "STOCK": "Stock qty", "STOCK_VAL": "Stock at cost",
         "ST": "Sale %", "SP": "Sold / Purch %", "RATIO": "Sold / Disp %", "SOLD": "Sold qty", "SALE": "Net sale",
         "COVER": "Cover days", "AVG_AGE": "Avg age", "AGED_QTY": "Aged qty", "AGED_VAL": "Aged value",
         "AGED_PCT": "Aged %", "QTY": "Qty", "VALUE": "Value", "MRP": "MRP", "RSP": "RSP"}


def _fmt(col, v):
    if pd.isna(v):
        return ""
    if col in PCT:
        return f"{v:.1f}%"
    if isinstance(v, pd.Timestamp):
        return f"{v:%d-%m-%Y}"
    if pd.api.types.is_number(v):
        return f"{v:,.0f}"
    return str(v).replace("₹", "Rs ")


def _table(df, names, width):
    df = df.drop(columns=HIDE, errors="ignore")
    names = {**NAMES, **names}
    cols = list(df.columns)
    full, df = df, df.head(MAX_ROWS)
    data = [[names.get(c, str(c).title()) for c in cols]]
    data += [[_fmt(c, v) for c, v in zip(cols, row)] for row in df.itertuples(index=False)]
    has_total = str(data[-1][0]).upper() == "TOTAL"
    if not has_total and cols[0] != "PERIOD":  # periods overlap, total galat hoga
        total = ["TOTAL"]
        for c in cols[1:]:
            ok = c not in NO_TOTAL and pd.api.types.is_numeric_dtype(full[c])
            total.append(_fmt(c, full[c].sum()) if ok else "")
        data.append(total)

    # column width content ke hisaab se; zyada columns ho to font chhota
    need = [max(stringWidth(r[i], "Helvetica-Bold", 8) for r in data) + 12 for i in range(len(cols))]
    scale = min(1.0, width / sum(need))
    size = 8 * scale
    t = Table(data, colWidths=[n * width / sum(need) for n in need], repeatRows=1)
    t.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
        ("FONTSIZE", (0, 0), (-1, -1), size),
        ("LEADING", (0, 0), (-1, -1), size * 1.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 6 * scale),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6 * scale),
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
        story += [Spacer(1, 10), Paragraph(escape(f"{heading} (top {MAX_ROWS} of {len(df)} rows)" if len(df) > MAX_ROWS else str(heading)),
                            styles["Heading3"]),
                  _table(df, names or {}, doc.width)]
    doc.build(story)
    return buf.getvalue()
