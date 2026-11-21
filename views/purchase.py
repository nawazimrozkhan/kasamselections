import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Purchase value", "Purchase qty"
TABS = ["DAILY", "WTD", "MTD", "YTD", "MONTH", "RANGE", "FESTIVAL", "PARTY-WISE", "TOP VENDORS"]


def _agg(df, cols):
    """Sum `cols` ({source: output name}) per PARTY (party as plain text so every report merges cleanly)."""
    out_cols = ["PARTY"] + list(cols.values())
    if df is None or df.empty or "PARTY" not in df.columns:
        return pd.DataFrame(columns=out_cols)
    g = (df.assign(PARTY=df["PARTY"].astype(str)).groupby("PARTY")[list(cols)].sum()
         .rename(columns=cols).reset_index())
    return g


def _party_table(cur: pd.DataFrame, disp: pd.DataFrame, sold: pd.DataFrame, stock: pd.DataFrame) -> pd.DataFrame:
    """One row per party: purchased, dispatched, sold, and what is left in stock."""
    if cur is not None and not cur.empty:
        p = (cur.assign(PARTY=cur["PARTY"].astype(str)).groupby("PARTY")
             .agg(INVOICES=("RECEIVE_NO", "nunique"), P_QTY=("QTY", "sum"), P_VAL=("VALUE", "sum")).reset_index())
    else:
        p = pd.DataFrame(columns=["PARTY", "INVOICES", "P_QTY", "P_VAL"])
    g = p
    for part in (_agg(disp, {"QTY": "D_QTY", "VALUE": "D_VAL"}),
                 _agg(sold, {"QTY": "S_QTY", "VALUE": "S_VAL"}),
                 _agg(stock, {"QTY": "STOCK", "VALUE": "STOCK_VAL"})):
        g = g.merge(part, on="PARTY", how="outer")
    num = [c for c in g.columns if c != "PARTY"]
    g[num] = g[num].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    g = g[(g[["P_QTY", "D_QTY", "S_QTY", "STOCK"]] != 0).any(axis=1)]
    denom = g["S_QTY"] + g["STOCK"]
    g["ST"] = (g["S_QTY"] / denom * 100).where(denom > 0)
    return g.sort_values(["P_VAL", "S_VAL"], ascending=False).reset_index(drop=True)


def render():
    ph("PURCHASE", "Goods inward (GRC) — party-wise purchase, stock & sell-through", "01")
    grc = da.purchase()
    if grc.empty:
        return cm.no_data("No purchase (GRC) data uploaded yet.")
    ctl = cm.page_controls(grc, "pur", include_ho_default=True)
    df, anchor, n = ctl.df, ctl.anchor, ctl.top_n
    if df.empty:
        return st.info("Nothing matches these filters.")

    sale = da.sale()
    sale_f = ctl.apply_to(sale)
    stock = da.stock()
    stock_f = ctl.apply_to(stock)

    sel = cm.tab_bar(TABS, "pur_tab")
    if sel in core.PERIODS:
        cm.period_overview(df, anchor, sel, entity_col="PARTY", entity_label="Party", n=n,
                           value_label=VALUE_LABEL, qty_label=QTY_LABEL, key="pur")

    elif sel == "MONTH":
        cm.month_overview(df, key="pur_month", entity_col="PARTY", entity_label="Party", n=n,
                          value_label=VALUE_LABEL, qty_label=QTY_LABEL)

    elif sel == "RANGE":
        cm.range_overview(df, anchor, entity_col="PARTY", entity_label="Party", n=n,
                          value_label=VALUE_LABEL, qty_label=QTY_LABEL, key="pur")

    elif sel == "FESTIVAL":
        cm.festival_overview(df, "pur", entity_col="PARTY", entity_label="Party", n=n,
                             value_label=VALUE_LABEL, qty_label=QTY_LABEL, anchor=anchor)

    elif sel == "PARTY-WISE":
        ph("PARTY-WISE REPORT", "kitna purchase · kitna dispatch · kitna sale · kitna stock bacha — party ke hisaab se", "")
        pick = st.radio("Period", ["All time", "DAILY", "WTD", "MTD", "YTD"], horizontal=True, key="pur_pp")
        disp_f = ctl.apply_to(da.dispatch())
        if pick == "All time":
            cur, cur_disp, cur_sale = df, disp_f, sale_f
        else:
            s, e = core.period_bounds(anchor, pick)
            cur, cur_disp, cur_sale = (core.slice_dates(x, s, e) for x in (df, disp_f, sale_f))
        g = _party_table(cur, cur_disp, cur_sale, stock_f)
        if g.empty:
            st.info("No purchase / dispatch / sale / stock for this period.")
        else:
            # one card below the other
            kpi_card("Purchased", fmt(g["P_VAL"].sum()), f'{fmt_qty(g["P_QTY"].sum())} units', "#1a2024")
            spacer(6)
            kpi_card("Dispatched", fmt(g["D_VAL"].sum()), f'{fmt_qty(g["D_QTY"].sum())} units', "#4c6b8a")
            spacer(6)
            kpi_card("Sold", fmt(g["S_VAL"].sum()), f'{fmt_qty(g["S_QTY"].sum())} units', "#008060")
            spacer(6)
            kpi_card("Stock left", fmt(g["STOCK_VAL"].sum()), f'{fmt_qty(g["STOCK"].sum())} units · at cost', "#c08a3e")
            spacer(8)
            panel(f"{len(g)} parties", html_table(g, [
                ("#", "#", "rank"), ("Party", "PARTY", "text"), ("Invoices", "INVOICES", "qty"),
                ("Purchase qty", "P_QTY", "qty"), ("Purchase value", "P_VAL", "money"),
                ("Dispatch qty", "D_QTY", "qty"), ("Dispatch value", "D_VAL", "money"),
                ("Sold qty", "S_QTY", "qty"), ("Net sale", "S_VAL", "money"),
                ("Stock qty", "STOCK", "qty"), ("Stock at cost", "STOCK_VAL", "money"),
                ("Sell-thru %", "ST", "pct")]))
            st.caption("Purchase = goods inward (GRC, at rate) · Dispatch = warehouse → stores (DCO, at rate) · "
                       "Sold = store sale (DSR, net) · Stock = current SMR stock at cost (a snapshot, not limited to the period) · "
                       "Sell-thru = sold ÷ (sold + stock).")
            cm.export_buttons({"Party-wise": g}, "party_wise_report", "pur_pw")

    elif sel == "TOP VENDORS":
        ph("TOP VENDORS", f"Top {max(n, 5)} by purchase value and by sale contribution", "")
        pick = st.radio("Period", ["YTD", "MTD", "WTD", "DAILY", "All time"], horizontal=True, key="pur_tv")
        k = max(n, 5)
        if pick == "All time":
            cur, cur_sale = df, sale_f
        else:
            s, e = core.period_bounds(anchor, pick)
            cur, cur_sale = core.slice_dates(df, s, e), core.slice_dates(sale_f, s, e)
        a, b = st.columns(2)
        with a:
            top = core.group_totals(cur, "PARTY").head(k)
            panel(f"Top {k} — by purchase value",
                  html_table(core.with_share(top), [("#", "#", "rank"), ("Party", "PARTY", "text"),
                                                    ("Qty", "QTY", "qty"), ("Value", "VALUE", "money"),
                                                    ("Share", "SHARE", "share")], max_height=False))
        with b:
            if cur_sale is None or cur_sale.empty or "PARTY" not in cur_sale.columns:
                panel(f"Top {k} — by sale contribution", '<div class="muted">Upload DSR to see this.</div>')
            else:
                tops = core.group_totals(cur_sale, "PARTY").head(k)
                panel(f"Top {k} — by sale contribution (store sale of their items)",
                      html_table(core.with_share(tops), [("#", "#", "rank"), ("Party", "PARTY", "text"),
                                                         ("Sold qty", "QTY", "qty"), ("Sale value", "VALUE", "money"),
                                                         ("Share", "SHARE", "share")], max_height=False))
