"""
views/common.py - blocks shared by Purchase / Dispatch / Sale / Stock so all pages
look and behave identically (period tabs, filters, Top/Bottom tables, breakdowns).
"""
from dataclasses import dataclass, field

import pandas as pd
import streamlit as st

import config
import core
from ui import (R, spacer, ph, panel, html_table, kpi_card, kpi_growth_html, fmt, fmt_qty, esc)
from pdf_export import sheets_to_pdf


@dataclass
class Controls:
    df: pd.DataFrame          # filtered data
    full: pd.DataFrame        # unfiltered (same page)
    anchor: pd.Timestamp
    top_n: int
    division: str = "All"
    section: str = "All"
    department: str = "All"
    stores: list = field(default_factory=list)
    parties: list = field(default_factory=list)

    def apply_to(self, other: pd.DataFrame) -> pd.DataFrame:
        """Same Division / Section / Department / Party filters on another dataset
        (e.g. sale or stock shown next to purchase)."""
        if other is None or other.empty:
            return other
        return core.apply_filters(other, self.division, self.section, self.department,
                                  parties=self.parties)


def tab_bar(labels, key: str) -> str:
    """Tab-style selector that renders ONLY the chosen tab."""
    if hasattr(st, "segmented_control"):
        sel = st.segmented_control("View", labels, default=labels[0], key=key,
                                   label_visibility="collapsed")
    else:
        sel = st.radio("View", labels, horizontal=True, key=key, label_visibility="collapsed")
    return sel if sel in labels else labels[0]


def no_data(msg="No data uploaded yet for this report. Upload it from the Upload page."):
    st.info(msg)


def page_controls(df: pd.DataFrame, key: str, include_ho_default=True, dated=True) -> Controls:
    """Sidebar controls shared by the content pages. Returns the filtered frame."""
    with st.sidebar:
        st.markdown("<hr style='border:none;border-top:1px solid #d3d9dc;margin:10px 0'>", unsafe_allow_html=True)
        R('<div style="font-size:9.5px;color:#7d8a92;text-transform:uppercase;letter-spacing:.8px;'
          'font-weight:700;margin-bottom:5px">Filters</div>')
        division = st.selectbox("Division", core.filter_options(df, "DIVISION"), key=f"{key}_div")
        section = st.selectbox("Section", core.filter_options(df, "SECTION"), key=f"{key}_sec")
        department = st.selectbox("Department", core.filter_options(df, "DEPARTMENT"), key=f"{key}_dep")
        stores, parties, firms = [], [], []
        if "STORE" in df.columns:
            all_stores = core.filter_options(df, "STORE")[1:]
            firm_of = {s: core.firm_of(s) for s in all_stores}
            firms = st.multiselect("Firm", sorted(set(firm_of.values())), key=f"{key}_firms")
            shown = [s for s in all_stores if not firms or firm_of[s] in firms]
            stores = st.multiselect("Stores", shown, key=f"{key}_stores")
        if "PARTY" in df.columns:
            parties = st.multiselect("Parties", core.filter_options(df, "PARTY")[1:], key=f"{key}_parties")
        include_ho = st.checkbox("Include HO / non-store sites", value=include_ho_default, key=f"{key}_ho")
        show_tb = st.checkbox("Show Top / Bottom only", value=False, key=f"{key}_tb")
        top_n = 0
        if show_tb:
            top_n = int(st.number_input("Top / Bottom N", min_value=1, max_value=50,
                                        value=config.DEFAULT_TOP_N, step=1, key=f"{key}_n"))
        anchor = None
        if dated and "DATE" in df.columns and not df.empty:
            lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
            anchor = pd.Timestamp(st.date_input("As of date", value=hi, min_value=lo, max_value=hi,
                                                key=f"{key}_asof_{hi}"))
        eff_stores = stores or ([s for s in all_stores if firm_of[s] in firms] if firms else [])
    filtered = core.apply_filters(df, division, section, department, include_ho,
                                  stores=eff_stores, parties=parties)
    return Controls(filtered, df, anchor, top_n, division, section, department, stores, parties)

# -- blocks ------------------------------------------------------------------
def _cat_table(cur: pd.DataFrame, col: str):
    g = core.with_share(core.group_totals(cur, col))
    return html_table(g, [(col.title(), col, "text"), ("Qty", "QTY", "qty"),
                          ("Value", "VALUE", "money"), ("Share", "SHARE", "share")])


def category_panels(cur: pd.DataFrame):
    cols = st.columns(3)
    for c, name in zip(cols, core.CATEGORY_COLS):
        with c:
            panel(f"By {name.title()}", _cat_table(cur, name))


def top_bottom_panels(cur: pd.DataFrame, entity_col: str, entity_label: str, n: int):
    """n = 0 -> every entity in one full list (default). n > 0 -> Top N / Bottom N side by side."""
    if not n:
        g = core.with_share(core.group_totals(cur, entity_col))
        g = g[g["VALUE"] != 0]
        panel(f"All {len(g)} {entity_label}s",
              html_table(g, [("#", "#", "rank"), (entity_label, entity_col, "text"),
                             ("Qty", "QTY", "qty"), ("Value", "VALUE", "money"),
                             ("Share", "SHARE", "share")]))
        return
    top, bottom = core.top_bottom(cur, entity_col, n)
    a, b = st.columns(2)
    cols = [("#", "#", "rank"), (entity_label, entity_col, "text"),
            ("Qty", "QTY", "qty"), ("Value", "VALUE", "money")]
    with a:
        panel(f"Top {n} {entity_label}s", html_table(top, cols, max_height=False))
    with b:
        panel(f"Bottom {n} {entity_label}s", html_table(bottom, cols, max_height=False))


def trend_chart(cur: pd.DataFrame, kind: str):
    t = core.trend(cur, kind)
    if t.empty:
        return
    st.bar_chart(t.set_index("PERIOD"), height=220, color="#008060")


def kpi_row(ov: dict, value_label: str, qty_label: str, entity_label: str, entity_count: int):
    t, ly = ov["totals"], ov["ly_totals"]
    g_ly = core.growth(t["VALUE"], ly["VALUE"]) if ov["ly_has_data"] else None
    g_lp = core.growth(t["VALUE"], ov["lp_totals"]["VALUE"]) if ov["lp_has_data"] else None
    gh = ""
    if g_ly is not None:
        gh += kpi_growth_html(g_ly, "vs LY")
    if g_lp is not None:
        gh += kpi_growth_html(g_lp, ov["lp_label"] or "vs prev")
    # one card below the other (full width), not four side by side
    kpi_card(value_label, fmt(t["VALUE"]), f'{ov["start"]:%d %b} – {ov["end"]:%d %b %Y}', "#1a2024", gh)
    spacer(6)
    kpi_card(qty_label, fmt_qty(t["QTY"]), f'{t["LINES"]:,} lines', "#4c6b8a")
    spacer(6)
    kpi_card("Avg / day", fmt(ov["avg_day"]), f'{ov["days"]} day(s)', "#c08a3e")
    spacer(6)
    kpi_card(entity_label, f"{entity_count:,}", "active in period", "#6a9b5e")


def _overview_body(ov: dict, title: str, trend_kind: str, *, entity_col: str, entity_label: str,
                   n: int, value_label: str, qty_label: str, key: str):
    cur = ov["cur"]
    ph(f"{title} OVERVIEW", f'{ov["start"]:%d %b %Y} → {ov["end"]:%d %b %Y}', title)
    if cur.empty:
        st.info("No data in this period.")
        return cur
    count = cur[entity_col].nunique() if entity_col in cur.columns else 0
    kpi_row(ov, value_label, qty_label, entity_label + "s", count)
    spacer(8)
    top_bottom_panels(cur, entity_col, entity_label, n)
    spacer(8)
    category_panels(cur)
    spacer(8)
    panel("Trend", "")
    trend_chart(cur, trend_kind)
    export_buttons(_overview_sheets(cur, entity_col, entity_label),
                   f"{key}_{ov['start']:%Y%m%d}_{ov['end']:%Y%m%d}", f"{key}_exp",
                   title=f"{title} Report",
                   subtitle=f"{ov['start']:%d %b %Y} to {ov['end']:%d %b %Y}",
                   names={"VALUE": value_label, "QTY": qty_label})
    return cur


def period_overview(df: pd.DataFrame, anchor, kind: str, *, entity_col: str, entity_label: str,
                    n: int, value_label: str, qty_label: str, key: str = "pov"):
    """Standard overview for DAILY / WTD / MTD / YTD. Returns the period slice.
    DAILY has its own date chooser and a comparison choice (same day last week / previous day)."""
    if anchor is None or df.empty or "DATE" not in df.columns:
        st.info("No data.")
        return df.iloc[0:0]
    if kind == "DAILY":
        lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
        default = min(max(pd.Timestamp(anchor).date(), lo), hi)
        c1, c2, _ = st.columns([1, 1, 2])
        day = pd.Timestamp(c1.date_input("Choose date", value=default, min_value=lo, max_value=hi,
                                         key=f"{key}_day_{default}"))
        cmp_ = c2.radio("Compare with", ["Same day last week", "Previous day"], horizontal=True,
                        key=f"{key}_cmp")
        if cmp_ == "Previous day":
            d = day - pd.Timedelta(days=1)
            ov = core.numbers_for_range(df, day, day, (d, d), "vs PD")
        else:
            ov = core.numbers_for_range(df, day, day, core.last_period_bounds(day, day, "DAILY"), "vs LW")
    else:
        ov = core.overview_numbers(df, anchor, kind)
    return _overview_body(ov, kind, kind, entity_col=entity_col, entity_label=entity_label, n=n,
                          value_label=value_label, qty_label=qty_label, key=key)


def month_overview(df: pd.DataFrame, *, entity_col: str, entity_label: str, n: int,
                   value_label: str, qty_label: str, key: str = "month"):
    """Any calendar month (vs same month last year and vs the previous month)."""
    if df.empty or "DATE" not in df.columns:
        st.info("No data.")
        return df
    hi = df["DATE"].max()
    months = sorted({(d.year, d.month) for d in df["DATE"].dt.to_period("M").unique()}, reverse=True)
    labels = [f"{y}-{m:02d}" for y, m in months]
    pick = st.selectbox("Month", labels, key=f"{key}_m")
    y, m = map(int, pick.split("-"))
    s, e = core.month_bounds(y, m, cap=hi)
    ps = s - pd.DateOffset(months=1)
    pe = min(ps + (e - s), ps + pd.offsets.MonthEnd(0))
    ov = core.numbers_for_range(df, s, e, (ps, pe), "vs prev month")
    return _overview_body(ov, "MONTH", "DAILY", entity_col=entity_col, entity_label=entity_label,
                          n=n, value_label=value_label, qty_label=qty_label, key=key)


def range_overview(df: pd.DataFrame, anchor=None, *, entity_col: str, entity_label: str, n: int,
                   value_label: str, qty_label: str, key: str):
    """Any From -> To range (vs same dates last year and the equally long period before)."""
    if df.empty or "DATE" not in df.columns:
        st.info("No data.")
        return df
    lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
    end_def = min(max(pd.Timestamp(anchor).date(), lo), hi) if anchor is not None else hi
    start_def = max(lo, (pd.Timestamp(end_def) - pd.Timedelta(days=6)).date())
    c1, c2, _ = st.columns([1, 1, 2])
    s = pd.Timestamp(c1.date_input("From", value=start_def, min_value=lo, max_value=hi,
                                   key=f"{key}_rf_{end_def}"))
    e = pd.Timestamp(c2.date_input("To", value=end_def, min_value=lo, max_value=hi,
                                   key=f"{key}_rt_{end_def}"))
    if s > e:
        st.warning("'From' date is after 'To' date.")
        return df.iloc[0:0]
    ov = core.numbers_for_range(df, s, e, core.previous_equal_period(s, e), "vs prev period")
    return _overview_body(ov, "RANGE", "YTD" if ov["days"] > 62 else "DAILY", entity_col=entity_col,
                          entity_label=entity_label, n=n, value_label=value_label,
                          qty_label=qty_label, key=key)


# -- export ------------------------------------------------------------------
def _plain(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.CategoricalDtype):
            out[c] = out[c].astype(object)
    return out


def _xlsx_bytes(sheets: dict) -> bytes:
    import io
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name, frame in sheets.items():
            frame.to_excel(xw, sheet_name=str(name)[:31], index=False)
    return buf.getvalue()


def export_buttons(sheets: dict, basename: str, key: str, title: str = None,
                   subtitle: str = "", names: dict = None):
    """CSV (first sheet) + Excel (every sheet) + PDF (every sheet) download buttons."""
    clean = {k: _plain(v) for k, v in sheets.items() if v is not None and not v.empty}
    if not clean:
        return
    first = next(iter(clean.values()))
    c1, c2, c3, _ = st.columns([1, 1, 1, 2])
    c1.download_button("Download CSV", first.to_csv(index=False).encode(), f"{basename}.csv",
                       "text/csv", key=f"{key}_csv")
    if sum(len(v) for v in clean.values()) <= 50000:
        c2.download_button("Download Excel", _xlsx_bytes(clean), f"{basename}.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           key=f"{key}_xlsx")
    c3.download_button("Download PDF", sheets_to_pdf(clean, title or basename.replace("_", " ").title(),
                                     subtitle or f"Generated: {pd.Timestamp.now():%d %b %Y}", names),
                       f"{basename}.pdf", "application/pdf", key=f"{key}_pdf")


def _overview_sheets(cur: pd.DataFrame, entity_col: str, entity_label: str) -> dict:
    sheets = {}
    if entity_col in cur.columns:
        sheets[f"By {entity_label}"] = core.with_share(core.group_totals(cur, entity_col))
    for c in core.CATEGORY_COLS:
        if c in cur.columns:
            sheets[f"By {c.title()}"] = core.with_share(core.group_totals(cur, c))
    if "DATE" in cur.columns:
        sheets["By Date"] = cur.groupby(cur["DATE"].dt.normalize())[["QTY", "VALUE"]].sum().reset_index()
    return sheets


def festival_picker(key: str, max_date):
    c1, c2 = st.columns(2)
    names = list(config.FESTIVALS.keys())
    name = c1.selectbox("Festival", names, key=f"{key}_fest")
    years = sorted(config.FESTIVALS[name].keys(), reverse=True)
    default_year = pd.Timestamp(max_date).year if max_date is not None else years[0]
    idx = years.index(default_year) if default_year in years else 0
    year = c2.selectbox("Year", years, index=idx, key=f"{key}_festyr")
    s, e = core.festival_bounds(name, year)
    st.caption(f"{name} {year}: {s:%d %b %Y} → {e:%d %b %Y}")
    return name, year, s, e


def festival_overview(df: pd.DataFrame, key: str, *, entity_col: str, entity_label: str,
                      n: int, value_label: str, qty_label: str, anchor=None):
    name, year, s, e = festival_picker(key, anchor)
    cur = core.slice_dates(df, s, e)
    prev_b = core.festival_bounds(name, year - 1)
    prev = core.slice_dates(df, *prev_b) if prev_b else None
    if cur.empty:
        st.info("No data in the selected festival window yet.")
        return cur
    t = core.totals(cur)
    g = core.growth(t["VALUE"], core.totals(prev)["VALUE"]) if (prev is not None and not prev.empty) else None
    kpi_card(f"{name} {year}", fmt(t["VALUE"]), f"{s:%d %b} – {e:%d %b}", "#1a2024",
             kpi_growth_html(g, f"vs {name} {year-1}"))
    spacer(6)
    kpi_card(qty_label, fmt_qty(t["QTY"]), f'{t["LINES"]:,} lines', "#4c6b8a")
    spacer(6)
    kpi_card(entity_label + "s", f"{cur[entity_col].nunique():,}", "active", "#6a9b5e")
    spacer(8)
    top_bottom_panels(cur, entity_col, entity_label, n)
    spacer(8)
    category_panels(cur)
    spacer(8)
    sheets = _overview_sheets(cur, entity_col, entity_label)
    sheets.pop("By Date", None)
    export_buttons(sheets, f"{key}_{name}_{year}", f"{key}_fest_exp",
                   title=f"{name} {year} - Festival Report",
                   subtitle=f"{s:%d %b %Y} to {e:%d %b %Y}",
                   names={"VALUE": value_label, "QTY": qty_label})
    return cur
