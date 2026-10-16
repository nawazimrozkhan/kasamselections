import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty
from views import common as cm


TABS = ["OVERVIEW", "PARTY-WISE", "AGEING", "ITEMS"]


def render():
    ph("STOCK", "Stock on hand (SMR) — kitna stock hai, kahan hai, kaunsa item", "04")
    smr = da.stock()
    if smr.empty:
        return cm.no_data("No stock (SMR) data uploaded yet.")
    ctl = cm.page_controls(smr, "stk", include_ho_default=True, dated=False)
    df = ctl.df[ctl.df["QTY"] != 0]
    n = ctl.top_n
    if df.empty:
        return st.info("No stock matches these filters.")

    status = da.status().get("SMR", {})
    snap = status.get("max_date")
    wh_names = {s for s in df["STORE"].astype(str).unique() if core.is_warehouse(s)}
    is_wh = df["STORE"].astype(str).isin(wh_names)
    wh, stores = df[is_wh], df[~is_wh]

    sel = cm.tab_bar(TABS, "stk_tab")
    if sel == "OVERVIEW":
        ph("STOCK OVERVIEW", f"snapshot of {snap}" if snap else "", "")
        c1, c2, c3, c4 = st.columns(4)
        with c1:
            kpi_card("Total stock", fmt_qty(df["QTY"].sum()), "units", "#1a2024")
        with c2:
            kpi_card("Stock at cost", fmt(df["VALUE"].sum()), "cost price × qty", "#4c6b8a")
        with c3:
            kpi_card("Stock at MRP", fmt(df["MRP VALUE"].sum()), "MRP × qty", "#c08a3e")
        with c4:
            kpi_card("Warehouse / stores", f'{fmt_qty(wh["QTY"].sum())} / {fmt_qty(stores["QTY"].sum())}',
                     "units", "#6a9b5e")
        spacer(8)
        cm.top_bottom_panels(stores, "STORE", "Store", n)
        spacer(8)
        g = core.with_share(core.group_totals(df, "STORE"))
        g["STORE"] = g["STORE"].astype(str)
        g["TYPE"] = ["Warehouse / HO" if s in wh_names else "Store" for s in g["STORE"]]
        panel("Stock by site (value at cost)", html_table(g, [
            ("#", "#", "rank"), ("Site", "STORE", "text"), ("Type", "TYPE", "text"),
            ("Qty", "QTY", "qty"), ("Value at cost", "VALUE", "money"), ("Share", "SHARE", "share")]))
        cm.export_buttons({"By site": g}, "stock_by_site", "stk_ov")
        spacer(8)
        cm.category_panels(df)

    elif sel == "PARTY-WISE":
        ph("PARTY-WISE STOCK", "stock attributed to a party via the barcode's latest purchase", "")
        if "PARTY" not in df.columns:
            st.info("Upload purchase (GRC) data so stock can be tied to parties.")
        else:
            g = core.with_share(core.group_totals(df.assign(PARTY=df["PARTY"].astype(object).fillna("UNMAPPED")), "PARTY"))
            panel(f"{len(g)} parties", html_table(g, [("#", "#", "rank"), ("Party", "PARTY", "text"),
                                                       ("Stock qty", "QTY", "qty"), ("Value at cost", "VALUE", "money"),
                                                       ("Share", "SHARE", "share")]))
            cm.export_buttons({"Party-wise": g}, "stock_party_wise", "stk_pw")

    elif sel == "AGEING":
        ph("STOCK AGEING", "days since last inward (older = slower)", "")
        if "INWARD DATE" not in df.columns or df["INWARD DATE"].isna().all() or not snap:
            st.info("This SMR export has no inward-date column.")
        else:
            ref = pd.Timestamp(snap)
            age = (ref - df["INWARD DATE"]).dt.days
            bucket = pd.cut(age, [-10_000, 30, 60, 90, 180, 365, 100_000],
                            labels=["0–30", "31–60", "61–90", "91–180", "181–365", "365+"])
            t = (df.assign(AGE=bucket.astype(object).fillna("No date"))
                 .groupby("AGE")[["QTY", "VALUE"]].sum().reset_index())
            order = ["0–30", "31–60", "61–90", "91–180", "181–365", "365+", "No date"]
            t["o"] = t["AGE"].map({k: i for i, k in enumerate(order)})
            t = core.with_share(t.sort_values("o"))
            panel("Age buckets (days since last inward)", html_table(t, [
                ("Age (days)", "AGE", "text"), ("Qty", "QTY", "qty"), ("Value at cost", "VALUE", "money"),
                ("Share", "SHARE", "share")], max_height=False))
            cm.export_buttons({"Ageing": t.drop(columns=["o"])}, "stock_ageing", "stk_age")

    elif sel == "ITEMS":
        ph("ITEMS", "barcode / style / brand search", "")
        c1, c2 = st.columns(2)
        stores_opts = ["All sites"] + sorted(df["STORE"].astype(str).unique())
        st_pick = c1.selectbox("Site", stores_opts, key="stk_site")
        q = c2.text_input("Search barcode / style / brand", key="stk_q")
        cur = df if st_pick == "All sites" else df[df["STORE"].astype(str) == st_pick]
        if q:
            ql = q.strip().lower()
            mask = cur["BARCODE"].astype(str).str.lower().str.contains(ql, na=False)
            for c in ("STYLE CODE", "BRAND"):
                if c in cur.columns:
                    mask |= cur[c].astype(str).str.lower().str.contains(ql, na=False)
            cur = cur[mask]
        grp = ["BARCODE"] + [c for c in ("STYLE CODE", "BRAND", "DIVISION", "SECTION", "DEPARTMENT") if c in cur.columns]
        g = (cur.groupby(grp, observed=True).agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), MRP=("MRP", "max"))
             .reset_index().sort_values("QTY", ascending=False))
        st.caption(f"{len(g):,} items" + (" — showing top 500" if len(g) > 500 else ""))
        cols = [("Barcode", "BARCODE", "text")]
        for c, lab in (("STYLE CODE", "Style"), ("BRAND", "Brand"), ("DIVISION", "Division"),
                       ("SECTION", "Section"), ("DEPARTMENT", "Department")):
            if c in g.columns:
                cols.append((lab, c, "text"))
        cols += [("MRP", "MRP", "money"), ("Stock qty", "QTY", "qty"), ("Value at cost", "VALUE", "money")]
        panel("Items", html_table(g.head(500), cols))
        cm.export_buttons({"Items": g}, "stock_items", "stk_items")
