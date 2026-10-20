import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty, esc
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Dispatch value", "Dispatch qty"
TABS = ["DAILY", "WTD", "MTD", "YTD", "MONTH", "RANGE", "FESTIVAL", "DISPATCH vs SALE", "TOP / BOTTOM STORES",
        "HIGH VALUE STORE", "ITEM-WISE"]


def _vs_sale_table(disp: pd.DataFrame, sale: pd.DataFrame, anchor) -> pd.DataFrame:
    rows = []
    for kind in core.PERIODS:
        s, e = core.period_bounds(anchor, kind)
        d = core.totals(core.slice_dates(disp, s, e))
        x = core.totals(core.slice_dates(sale, s, e)) if not sale.empty else {"QTY": 0, "VALUE": 0}
        rows.append({"PERIOD": kind, "D_QTY": d["QTY"], "D_VAL": d["VALUE"],
                     "S_QTY": x["QTY"], "S_VAL": x["VALUE"],
                     "RATIO": (x["QTY"] / d["QTY"] * 100) if d["QTY"] else None})
    return pd.DataFrame(rows)


def render():
    ph("DISPATCH", "Warehouse → store (DCO) — what went out, versus what sold and what is left", "02")
    dco = da.dispatch()
    if dco.empty:
        return cm.no_data("No dispatch (DCO) data uploaded yet.")

    ctl = cm.page_controls(dco, "dis", include_ho_default=True)
    with st.sidebar:
        status_opts = ["All"] + (sorted(dco["STATUS"].dropna().astype(str).unique())
                                 if "STATUS" in dco.columns else [])
        status = st.selectbox("DCO status", status_opts, key="dis_status",
                              help="Received = store confirmed. Pending / Invoiced are not confirmed yet.")
    df = ctl.df
    if status != "All" and "STATUS" in df.columns:
        df = df[df["STATUS"].astype(str) == status]
    anchor, n = ctl.anchor, ctl.top_n
    if df.empty:
        return st.info("Nothing matches these filters.")

    sale = da.sale()
    sale_f = ctl.apply_to(sale)
    stock = da.stock()
    stock_f = ctl.apply_to(stock)

    sel = cm.tab_bar(TABS, "dis_tab")
    if sel in core.PERIODS:
        cm.period_overview(df, anchor, sel, entity_col="STORE", entity_label="Store", n=n,
                           value_label=VALUE_LABEL, qty_label=QTY_LABEL, key="dis")

    elif sel == "MONTH":
        cm.month_overview(df, key="dis_month", entity_col="STORE", entity_label="Store", n=n,
                          value_label=VALUE_LABEL, qty_label=QTY_LABEL)

    elif sel == "RANGE":
        cm.range_overview(df, anchor, entity_col="STORE", entity_label="Store", n=n,
                          value_label=VALUE_LABEL, qty_label=QTY_LABEL, key="dis")

    elif sel == "FESTIVAL":
        cm.festival_overview(df, "dis", entity_col="STORE", entity_label="Store", n=n,
                             value_label=VALUE_LABEL, qty_label=QTY_LABEL, anchor=anchor)

    elif sel == "DISPATCH vs SALE":
        ph("DISPATCH vs SALE", "same periods, same filters", "")
        t = _vs_sale_table(df, sale_f, anchor)
        panel("All periods", html_table(t, [
            ("Period", "PERIOD", "text"), ("Dispatched qty", "D_QTY", "qty"), ("Dispatched value", "D_VAL", "money"),
            ("Sold qty", "S_QTY", "qty"), ("Sale value", "S_VAL", "money"),
            ("Sold ÷ dispatched", "RATIO", "pct")], max_height=False))
        st.caption("Dispatch value is at purchase rate; sale value is net sale (RSP-based).")
        spacer(8)
        pick = st.radio("Store-wise for", core.PERIODS, horizontal=True, index=2, key="dis_vs_pick")
        s, e = core.period_bounds(anchor, pick)
        d = core.group_totals(core.slice_dates(df, s, e), "STORE").rename(columns={"QTY": "D_QTY", "VALUE": "D_VAL"})
        x = (core.group_totals(core.slice_dates(sale_f, s, e), "STORE").rename(columns={"QTY": "S_QTY", "VALUE": "S_VAL"})
             if not sale_f.empty else pd.DataFrame(columns=["STORE", "S_QTY", "S_VAL"]))
        k = (stock_f.groupby("STORE", observed=True)["QTY"].sum().rename("STOCK").reset_index()
             if not stock_f.empty else pd.DataFrame(columns=["STORE", "STOCK"]))
        m = d.merge(x, on="STORE", how="outer").merge(k, on="STORE", how="left").fillna(0)
        m["STORE"] = m["STORE"].astype(str)
        m["RATIO"] = (m["S_QTY"] / m["D_QTY"] * 100).where(m["D_QTY"] > 0)
        m = m[(m["D_QTY"] > 0) | (m["S_QTY"] > 0)].sort_values("D_VAL", ascending=False)
        panel(f"Store-wise · {pick}", html_table(m, [
            ("#", "#", "rank"), ("Store", "STORE", "text"), ("Dispatched qty", "D_QTY", "qty"),
            ("Dispatched value", "D_VAL", "money"), ("Sold qty", "S_QTY", "qty"),
            ("Stock now", "STOCK", "qty"), ("Sold ÷ dispatched", "RATIO", "pct")]))
        cm.export_buttons({"Store-wise": m, "All periods": t}, f"dispatch_vs_sale_{pick.lower()}", "dis_vs")

    elif sel == "TOP / BOTTOM STORES":
        ph("TOP / BOTTOM STORES", f"by dispatch value · N = {n} (change in sidebar)", "")
        pick = st.radio("Period", core.PERIODS + ["All time"], horizontal=True, index=2, key="dis_tb")
        cur = df if pick == "All time" else core.slice_dates(df, *core.period_bounds(anchor, pick))
        cm.top_bottom_panels(cur, "STORE", "Store", n)
        cm.export_buttons({"Stores": core.with_share(core.group_totals(cur, "STORE"))},
                          f"dispatch_top_bottom_{pick.lower().replace(' ', '_')}", "dis_tb")

    elif sel == "HIGH VALUE STORE":
        ph("HIGH VALUE CONTRIBUTION STORE", "which store receives the most value", "")
        pick = st.radio("Period", core.PERIODS + ["All time"], horizontal=True, index=3, key="dis_hv")
        cur = df if pick == "All time" else core.slice_dates(df, *core.period_bounds(anchor, pick))
        g = core.with_share(core.group_totals(cur, "STORE"))
        if g.empty:
            st.info("No dispatch in this period.")
        else:
            top = g.iloc[0]
            c1, c2, c3 = st.columns(3)
            with c1:
                kpi_card("Highest-value store", str(top["STORE"]), pick, "#1a2024")
            with c2:
                kpi_card("Value dispatched", fmt(top["VALUE"]), f'{top["SHARE"]:.1f}% of total', "#008060")
            with c3:
                kpi_card("Qty dispatched", fmt_qty(top["QTY"]), "", "#4c6b8a")
            spacer(8)
            panel("All stores by value", html_table(g, [("#", "#", "rank"), ("Store", "STORE", "text"),
                                                         ("Qty", "QTY", "qty"), ("Value", "VALUE", "money"),
                                                         ("Share", "SHARE", "share")]))
            cm.export_buttons({"Stores": g}, f"dispatch_high_value_{pick.lower().replace(' ', '_')}", "dis_hv")

    elif sel == "ITEM-WISE":
        ph("ITEM-WISE", "barcode: dispatched vs sold vs stock remaining at store", "")
        pick = st.radio("Period", core.PERIODS + ["All time"], horizontal=True, index=3, key="dis_item_p")
        if pick == "All time":
            s, e = None, None
        else:
            s, e = core.period_bounds(anchor, pick)
        st.caption("Barcode-level data is read only for the months in the selected period.")
        if not st.checkbox("Load barcode-level data", key="dis_it_go"):
            return
        raw_d = da.items("DCO", s, e)
        raw_s = da.items("DSR", s, e)
        raw_k = da.items("SMR")
        if raw_d.empty:
            return st.info("No dispatch in this period.")
        # same Division / Section / Department / Party filters as the rest of the page
        raw_d, raw_s, raw_k = ctl.apply_to(raw_d), ctl.apply_to(raw_s), ctl.apply_to(raw_k)
        stores = ["All stores"] + sorted(raw_d["STORE"].astype(str).unique())
        pick_store = st.selectbox("Store", stores, key="dis_item_store")
        if pick_store != "All stores":
            raw_d = raw_d[raw_d["STORE"].astype(str) == pick_store]
            raw_s = raw_s[raw_s["STORE"].astype(str) == pick_store] if not raw_s.empty else raw_s
            raw_k = raw_k[raw_k["STORE"].astype(str) == pick_store] if not raw_k.empty else raw_k
        g = (raw_d.groupby("BARCODE", observed=True)[["QTY", "VALUE"]].sum()
             .rename(columns={"QTY": "D_QTY", "VALUE": "D_VAL"}).reset_index())
        for src, name in ((raw_s, "S_QTY"), (raw_k, "STOCK")):
            if src is not None and not src.empty:
                t = src.groupby("BARCODE", observed=True)["QTY"].sum().rename(name).reset_index()
                g = g.merge(t, on="BARCODE", how="left")
            else:
                g[name] = 0.0
        g[["S_QTY", "STOCK"]] = g[["S_QTY", "STOCK"]].fillna(0)
        q = st.text_input("Search barcode", key="dis_item_q")
        if q:
            g = g[g["BARCODE"].astype(str).str.contains(q.strip(), case=False, na=False)]
        g = g.sort_values("D_QTY", ascending=False)
        st.caption(f"{len(g):,} barcodes" + (" — showing top 500" if len(g) > 500 else ""))
        panel("Dispatched vs sold vs stock", html_table(g.head(500), [
            ("Barcode", "BARCODE", "text"), ("Dispatched qty", "D_QTY", "qty"),
            ("Dispatched value", "D_VAL", "money"), ("Sold qty", "S_QTY", "qty"),
            ("Stock now", "STOCK", "qty")]))
        cm.export_buttons({"Items": g}, "dispatch_item_wise", "dis_item")