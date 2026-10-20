import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Purchase value", "Purchase qty"
TABS = ["DAILY", "WTD", "MTD", "YTD", "MONTH", "RANGE", "FESTIVAL", "PARTY-WISE", "TOP VENDORS"]


def _party_table(cur: pd.DataFrame, sold: pd.DataFrame, stock: pd.DataFrame) -> pd.DataFrame:
    g = cur.groupby("PARTY", observed=True).agg(
        INVOICES=("RECEIVE_NO", "nunique"), QTY=("QTY", "sum"), VALUE=("VALUE", "sum")).reset_index()
    if sold is not None and not sold.empty and "PARTY" in sold.columns:
        s = sold.groupby("PARTY", observed=True)["QTY"].sum().rename("SOLD").reset_index()
        g = g.merge(s, on="PARTY", how="left")
    else:
        g["SOLD"] = 0.0
    if stock is not None and not stock.empty and "PARTY" in stock.columns:
        k = stock.groupby("PARTY", observed=True)["QTY"].sum().rename("STOCK").reset_index()
        g = g.merge(k, on="PARTY", how="left")
    else:
        g["STOCK"] = 0.0
    g[["SOLD", "STOCK"]] = g[["SOLD", "STOCK"]].fillna(0.0)
    denom = g["SOLD"] + g["STOCK"]
    g["ST"] = (g["SOLD"] / denom * 100).where(denom > 0)
    g = core.with_share(g.sort_values("VALUE", ascending=False))
    return g.reset_index(drop=True)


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
        ph("PARTY-WISE PURCHASE REPORT", "purchase vs sale vs stock per party", "")
        pick = st.radio("Period", ["All time", "DAILY", "WTD", "MTD", "YTD"], horizontal=True, key="pur_pp")
        if pick == "All time":
            cur, cur_sale = df, sale_f
        else:
            s, e = core.period_bounds(anchor, pick)
            cur, cur_sale = core.slice_dates(df, s, e), core.slice_dates(sale_f, s, e)
        if cur.empty:
            st.info("No purchases in this period.")
        else:
            g = _party_table(cur, cur_sale, stock_f)
            panel(f"{len(g)} parties", html_table(g, [
                ("#", "#", "rank"), ("Party", "PARTY", "text"), ("Invoices", "INVOICES", "qty"),
                ("Purchase qty", "QTY", "qty"), ("Purchase value", "VALUE", "money"),
                ("Share", "SHARE", "share"), ("Sold qty", "SOLD", "qty"),
                ("Stock now", "STOCK", "qty"), ("Sell-thru %", "ST", "pct")]))
            st.caption("Sold = store sale (DSR) of that party's items in the same period · Stock now = current SMR "
                       "stock, attributed to the party via the barcode's latest purchase · Sell-thru = sold ÷ (sold + stock).")
            cm.export_buttons({"Party-wise": g.drop(columns=["SHARE"])}, "party_wise_purchase", "pur_pw")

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
