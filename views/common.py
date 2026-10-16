"""
views/common.py — blocks shared by Purchase / Dispatch / Sale / Stock so all
pages look and behave identically (same period tabs, same filters, same
Top/Bottom tables, same category breakdown).
"""
from dataclasses import dataclass

import pandas as pd
import streamlit as st

import config
import core
from ui import (R, spacer, ph, panel, html_table, kpi_card, kpi_growth_html, fmt, fmt_qty, esc)


@dataclass
class Controls:
    df: pd.DataFrame          # filtered data
    full: pd.DataFrame        # unfiltered (same page) — for cross-page lookups
    anchor: pd.Timestamp
    top_n: int
    division: str
    section: str
    department: str
    party: str = "All"
    brand: str = "All"

    def apply_to(self, other: pd.DataFrame) -> pd.DataFrame:
        """Apply the same Division / Section / Department / Party / Brand filters to
        another dataset (e.g. sale or stock shown next to purchase)."""
        if other is None or other.empty:
            return other
        return core.apply_filters(other, self.division, self.section, self.department,
                                  party=self.party, brand=self.brand)


def tab_bar(labels, key: str) -> str:
    """Tab-style selector that renders ONLY the chosen tab (st.tabs would compute
    every tab on every click — too slow on millions of rows)."""
    sel = None
    if hasattr(st, "segmented_control"):
        sel = st.segmented_control("View", labels, default=labels[0], key=key,
                                   label_visibility="collapsed")
    else:
        sel = st.radio("View", labels, horizontal=True, key=key, label_visibility="collapsed")
    return sel if sel in labels else labels[0]          # un-clicking keeps the first tab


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
        party = brand = "All"
        if "PARTY" in df.columns:
            party = st.selectbox("Party", core.filter_options(df, "PARTY"), key=f"{key}_party")
        if "BRAND" in df.columns:
            brand = st.selectbox("Brand", core.filter_options(df, "BRAND"), key=f"{key}_brand")
        include_ho = st.checkbox("Include HO / non-store sites", value=include_ho_default, key=f"{key}_ho")
        top_n = int(st.number_input("Top / Bottom N", min_value=1, max_value=50,
                                    value=config.DEFAULT_TOP_N, step=1, key=f"{key}_n"))
        anchor = None
        if dated and "DATE" in df.columns and not df.empty:
            lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
            anchor = pd.Timestamp(st.date_input("As of date", value=hi, min_value=lo, max_value=hi,
                                                key=f"{key}_asof_{hi}"))
    filtered = core.apply_filters(df, division, section, department, include_ho,
                                  party=party, brand=brand)
    return Controls(filtered, df, anchor, top_n, division, section, department, party, brand)


# ── blocks ────────────────────────────────────────────────────────────────────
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
    t = t.set_index("PERIOD")
    st.bar_chart(t, height=220, color="#008060")


def kpi_row(ov: dict, value_label: str, qty_label: str, entity_label: str, entity_count: int):
    t = ov["totals"]
    ly = ov["ly_totals"]
    g_ly = core.growth(t["VALUE"], ly["VALUE"]) if ov["ly_has_data"] else None
    g_lp = core.growth(t["VALUE"], ov["lp_totals"]["VALUE"]) if ov["lp_has_data"] else None
    gh = ""
    if g_ly is not None:
        gh += kpi_growth_html(g_ly, "vs LY")
    if g_lp is not None:
        gh += kpi_growth_html(g_lp, ov["lp_label"])
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card(value_label, fmt(t["VALUE"]), f'{ov["start"]:%d %b} – {ov["end"]:%d %b %Y}', "#1a2024", gh)
    with c2:
        kpi_card(qty_label, fmt_qty(t["QTY"]), f'{t["LINES"]:,} lines', "#4c6b8a")
    with c3:
        kpi_card("Avg / day", fmt(ov["avg_day"]), f'{ov["days"]} day(s)', "#c08a3e")
    with c4:
        kpi_card(entity_label, f"{entity_count:,}", "active in period", "#6a9b5e")


def period_overview(df: pd.DataFrame, anchor, kind: str, *, entity_col: str, entity_label: str,
                    n: int, value_label: str, qty_label: str, key: str = "pov"):
    """The standard overview for Daily / WTD / MTD / YTD. Returns the period slice.
    The DAILY tab carries its own date chooser (defaults to the sidebar "As of date")."""
    if kind == "DAILY" and anchor is not None and "DATE" in df.columns and not df.empty:
        lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
        default = min(max(pd.Timestamp(anchor).date(), lo), hi)
        c1, _ = st.columns([1, 3])
        anchor = pd.Timestamp(c1.date_input("Choose date", value=default, min_value=lo, max_value=hi,
                                            key=f"{key}_day_{default}"))
    ov = core.overview_numbers(df, anchor, kind)
    return _overview_body(ov, kind, kind, entity_col=entity_col, entity_label=entity_label, n=n,
                          value_label=value_label, qty_label=qty_label, key=key)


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
                   f"{key}_{title.lower()}_{ov['start']:%Y%m%d}_{ov['end']:%Y%m%d}", f"{key}_{title}_exp")
    return cur


def range_overview(df: pd.DataFrame, anchor, *, entity_col: str, entity_label: str, n: int,
                   value_label: str, qty_label: str, key: str):
    """Overview for any From → To date range (compares with the same dates last year
    and with the equally long period just before)."""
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
    cur = core.slice_dates(df, s, e)
    ly = core.slice_dates(df, *core.last_year_bounds(s, e))
    days = core.n_days(s, e)
    pe = s - pd.Timedelta(days=1)
    lp = core.slice_dates(df, pe - pd.Timedelta(days=days - 1), pe)
    t = core.totals(cur)
    ov = {"start": s, "end": e, "cur": cur, "days": days, "totals": t,
          "avg_day": t["VALUE"] / days if days else 0.0,
          "ly_totals": core.totals(ly), "ly_has_data": not ly.empty,
          "lp_totals": core.totals(lp), "lp_has_data": not lp.empty, "lp_label": "vs prev"}
    return _overview_body(ov, "RANGE", "YTD" if days > 62 else "DAILY", entity_col=entity_col,
                          entity_label=entity_label, n=n, value_label=value_label,
                          qty_label=qty_label, key=key)


# ── export ────────────────────────────────────────────────────────────────────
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


def export_buttons(sheets: dict, basename: str, key: str):
    """CSV (first sheet) + Excel (every sheet) download buttons."""
    clean = {k: _plain(v) for k, v in sheets.items() if v is not None and not v.empty}
    if not clean:
        return
    first = next(iter(clean.values()))
    c1, c2, _ = st.columns([1, 1, 3])
    c1.download_button("Download CSV", first.to_csv(index=False).encode(), f"{basename}.csv",
                       "text/csv", key=f"{key}_csv")
    c2.download_button("Download Excel", _xlsx_bytes(clean), f"{basename}.xlsx",
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                       key=f"{key}_xlsx")


def _overview_sheets(cur: pd.DataFrame, entity_col: str, entity_label: str) -> dict:
    sheets = {}
    if entity_col in cur.columns:
        sheets[f"By {entity_label}"] = core.with_share(core.group_totals(cur, entity_col))
    for c in core.CATEGORY_COLS:
        if c in cur.columns:
            sheets[f"By {c.title()}"] = core.with_share(core.group_totals(cur, c))
    if "DATE" in cur.columns:
        d = cur.groupby(cur["DATE"].dt.normalize())[["QTY", "VALUE"]].sum().reset_index()
        sheets["By Date"] = d
    return sheets


def festival_picker(key: str, max_date):
    """Festival + year → (name, year, start, end)."""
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
                      n: int, value_label: str, qty_label: str, anchor):
    name, year, s, e = festival_picker(key, anchor)
    cur = core.slice_dates(df, s, e)
    prev_b = core.festival_bounds(name, year - 1)
    prev = core.slice_dates(df, *prev_b) if prev_b else None
    if cur.empty:
        st.info("No data in the selected festival window yet.")
        return cur
    t = core.totals(cur)
    g = core.growth(t["VALUE"], core.totals(prev)["VALUE"]) if (prev is not None and not prev.empty) else None
    c1, c2, c3 = st.columns(3)
    with c1:
        kpi_card(f"{name} {year}", fmt(t["VALUE"]), f"{s:%d %b} – {e:%d %b}", "#1a2024",
                 kpi_growth_html(g, f"vs {name} {year-1}"))
    with c2:
        kpi_card(qty_label, fmt_qty(t["QTY"]), f'{t["LINES"]:,} lines', "#4c6b8a")
    with c3:
        kpi_card(entity_label + "s", f"{cur[entity_col].nunique():,}", "active", "#6a9b5e")
    spacer(8)
    top_bottom_panels(cur, entity_col, entity_label, n)
    spacer(8)
    category_panels(cur)
    return cur
