"""
views/daily.py - 00 DAILY: one-day store-wise sale dashboard (KPI rings, store table with bars,
division mix, last-14-days trend). Firm and store filters, same as the rest of the app.
"""
import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, kpi_card, kpi_growth_html, fmt, esc, gp_pill
from views import common as cm


def _store_table(m: pd.DataFrame, tot_today: float, tot_yest: float) -> str:
    mx = float(m["TODAY"].max()) or 1.0
    rows = []
    for _, r in m.iterrows():
        w = r["TODAY"] / mx * 100
        rows.append(
            f'<tr><td>{esc(r["STORE"])}</td><td class="muted">{esc(core.firm_of(r["STORE"]))}</td>'
            f'<td style="min-width:230px"><div class="bt"><div class="bf" style="width:{w:.0f}%;background:#008060"></div></div>'
            f'<span class="mono">{fmt(r["TODAY"])}</span></td>'
            f'<td class="mono tr">{r["SHARE"]:.1f}%</td><td class="mono tr">{fmt(r["YEST"])}</td>'
            f'<td class="tr">{gp_pill(core.growth(r["TODAY"], r["YEST"]))}</td></tr>')
    rows.append(
        f'<tr style="background:#f0f2f3;font-weight:700"><td>TOTAL</td><td></td>'
        f'<td class="mono">{fmt(tot_today)}</td><td class="mono tr">100%</td>'
        f'<td class="mono tr">{fmt(tot_yest)}</td><td class="tr">{gp_pill(core.growth(tot_today, tot_yest))}</td></tr>')
    head = ('<th>Store</th><th>Firm</th><th>Today · net sale</th><th class="tr">Contrib %</th>'
            '<th class="tr">Yesterday</th><th class="tr">vs yesterday</th>')
    return (f'<div class="scroll" style="max-height:520px"><table><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _division_mix(t_df: pd.DataFrame) -> str:
    g = core.with_share(core.group_totals(t_df, "DIVISION"))
    if g.empty:
        return '<div class="muted">No sale.</div>'
    mx = float(g["VALUE"].max()) or 1.0
    colors = ["#008060", "#c08a3e", "#4c6b8a", "#b03a2e", "#6a9b5e", "#8a5a9b", "#7d8a92"]
    out = []
    for i, (_, r) in enumerate(g.iterrows()):
        c = colors[i % len(colors)]
        out.append(
            f'<div style="margin-bottom:12px"><div style="display:flex;justify-content:space-between;font-size:11px">'
            f'<b style="color:{c}">{esc(r["DIVISION"])}</b><span class="mono">{fmt(r["VALUE"])}</span></div>'
            f'<div class="bt" style="height:5px"><div class="bf" style="height:5px;width:{r["VALUE"] / mx * 100:.0f}%;background:{c}"></div></div>'
            f'<div class="muted" style="font-size:9.5px">{r["SHARE"]:.1f}%</div></div>')
    return "".join(out)


def render():
    ph("DAILY SALES", "store-wise sale for a day · vs yesterday and last year", "00")
    full = da.sale()
    if full.empty:
        return cm.no_data("No store sale (DSR) data uploaded yet.")
    full = core.apply_filters(full, include_ho=False)
    lo, hi = full["DATE"].min().date(), full["DATE"].max().date()

    with st.sidebar:
        st.markdown("<hr style='border:none;border-top:1px solid #d3d9dc;margin:10px 0'>", unsafe_allow_html=True)
        all_stores = sorted(full["STORE"].astype(str).unique())
        firms = st.multiselect("Firm", sorted({core.firm_of(s) for s in all_stores}), key="day_firms")
        shown = [s for s in all_stores if not firms or core.firm_of(s) in firms]
        stores = st.multiselect("Store filter", shown, key="day_stores")

    c1, _ = st.columns([1, 4])
    day = pd.Timestamp(c1.date_input("Date", value=hi, min_value=lo, max_value=hi, key="day_date"))

    keep = set(stores) if stores else set(shown)
    df = full[full["STORE"].astype(str).isin(keep)]

    prev, ly = day - pd.Timedelta(days=1), day - pd.DateOffset(years=1)
    t_df, y_df, l_df = (core.slice_dates(df, d, d) for d in (day, prev, ly))
    if t_df.empty:
        return st.info(f"No sale on {day:%d %b %Y} for this selection.")
    tv, yv, lv = float(t_df["VALUE"].sum()), float(y_df["VALUE"].sum()), float(l_df["VALUE"].sum())

    n_today = int(t_df.loc[t_df["VALUE"] > 0, "STORE"].astype(str).nunique())
    n_total = int(core.slice_dates(df, day - pd.Timedelta(days=29), day)["STORE"].astype(str).nunique())
    a, b, c, d, e = st.columns(5)
    with a:
        kpi_card("Today's sale" if day == pd.Timestamp(hi) else "Sale", fmt(tv), f"{day:%d %b %Y}", "#1a2024",
                 kpi_growth_html(core.growth(tv, yv), "vs yesterday"))
    with b:
        kpi_card("Yesterday", fmt(yv), f"{prev:%d %b %Y}", "#7d8a92")
    with c:
        kpi_card("Same day LY", fmt(lv) if lv else "N/A", f"{ly:%d %b %Y}", "#c08a3e",
                 kpi_growth_html(core.growth(tv, lv), "YoY") if lv else "")
    with d:
        kpi_card("Stores reporting", f"{n_today} of {n_total}", "active in last 30 days", "#4c6b8a")
    with e:
        kpi_card("Avg / store", fmt(tv / n_today if n_today else 0), "active stores only", "#6a9b5e")

    g = t_df.groupby(t_df["STORE"].astype(str))["VALUE"].sum().rename("TODAY")
    y = y_df.groupby(y_df["STORE"].astype(str))["VALUE"].sum().rename("YEST")
    m = pd.concat([g, y], axis=1).fillna(0.0)
    m.index.name = "STORE"
    m = m.reset_index()
    m = m[(m["TODAY"] > 0) | (m["YEST"] > 0)].sort_values("TODAY", ascending=False)
    m["SHARE"] = (m["TODAY"] / tv * 100) if tv else 0.0

    left, right = st.columns([3, 2])
    with left:
        panel(f"Store-wise · {day:%d %b} vs {prev:%d %b}", _store_table(m, tv, yv))
    with right:
        panel("Division mix · day", _division_mix(t_df))

    cm.export_buttons({"Store-wise": m, "Division": core.with_share(core.group_totals(t_df, "DIVISION"))},
                      f"daily_{day:%Y%m%d}", "day_exp")
    st.markdown("")
    panel("Last 14 days · daily trend", "")
    cm.trend_chart(core.slice_dates(df, day - pd.Timedelta(days=13), day), "DAILY")