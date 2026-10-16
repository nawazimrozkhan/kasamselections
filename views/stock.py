import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty, heat_table
from views import common as cm

TABS = ["OVERVIEW", "PARTY-WISE", "AGEING", "ITEMS"]
AGE_ORDER = ["0–30", "31–60", "61–90", "91–180", "181–365", "365+", "No date"]


def render():
    ph("STOCK", "Stock on hand (SMR) — kitna stock hai, kahan hai, kaunsa party / item", "04")
    smr = da.stock()
    if smr.empty:
        return cm.no_data("No stock (SMR) data uploaded yet.")
    ctl = cm.page_controls(smr, "stk", include_ho_default=True, dated=False)
    df = ctl.df[ctl.df["QTY"] != 0]
    n = ctl.top_n
    if df.empty:
        return st.info("No stock matches these filters.")

    snap = da.stock_snapshot()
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
            kpi_card("Stock at MRP", fmt(df["MRPVALUE"].sum()), "MRP × qty", "#c08a3e")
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
        spacer(8)
        cm.category_panels(df)

    elif sel == "PARTY-WISE":
        ph("PARTY-WISE STOCK", "party = the item's SUB CATEGORY", "")
        g = core.with_share(core.group_totals(df, "PARTY"))
        g["PARTY"] = g["PARTY"].astype(str)
        panel(f"{len(g)} parties", html_table(g, [("#", "#", "rank"), ("Party", "PARTY", "text"),
                                                   ("Stock qty", "QTY", "qty"), ("Value at cost", "VALUE", "money"),
                                                   ("Share", "SHARE", "share")]))
        st.download_button("Download party stock (CSV)", g.drop(columns=["SHARE"]).to_csv(index=False).encode(),
                           "party_stock.csv", "text/csv")

    elif sel == "AGEING":
        ph("STOCK AGEING", "days since last inward (older = slower)", "")
        t = df.groupby("AGE", observed=True)[["QTY", "VALUE"]].sum().reset_index()
        t["AGE"] = t["AGE"].astype(str)
        t["o"] = t["AGE"].map({k: i for i, k in enumerate(AGE_ORDER)})
        t = core.with_share(t.sort_values("o"))
        panel("Age buckets (days since last inward)", html_table(t, [
            ("Age (days)", "AGE", "text"), ("Qty", "QTY", "qty"), ("Value at cost", "VALUE", "money"),
            ("Share", "SHARE", "share")], max_height=False))
        spacer(8)
        by = st.radio("Break the ageing down by", ["SECTION", "DEPARTMENT", "PARTY", "STORE"], horizontal=True, key="stk_age_by")
        top = core.group_totals(df, by).head(15)[by].astype(str).tolist()
        sub = df[df[by].astype(str).isin(top)]
        pv = (sub.assign(**{by: sub[by].astype(str), "AGE": sub["AGE"].astype(str)})
              .pivot_table(index=by, columns="AGE", values="QTY", aggfunc="sum", fill_value=0, observed=True))
        pv = pv[[c for c in AGE_ORDER if c in pv.columns]]
        pv["TOTAL"] = pv.sum(axis=1)
        panel(f"Top 15 {by.lower()}s — stock qty by age", heat_table(pv.sort_values("TOTAL", ascending=False), money=False))

    elif sel == "ITEMS":
        ph("ITEMS", "barcode / style / brand search (reads the current stock snapshot)", "")
        stores_opts = ["All sites"] + sorted(df["STORE"].astype(str).unique())
        c1, c2 = st.columns(2)
        st_pick = c1.selectbox("Site", stores_opts, key="stk_site")
        q = c2.text_input("Search barcode / style / brand", key="stk_q")
        if not st.checkbox("Load barcode-level stock", value=False, key="stk_it_go",
                           help="Reads the current stock snapshot (about 5 lakh rows)."):
            return st.caption("Tick the box to load.")
        cur = core.apply_filters(da.items("SMR"), ctl.division, ctl.section, ctl.department, include_ho=True,
                                 stores=[st_pick] if st_pick != "All sites" else None,
                                 parties=st.session_state.get("stk_parties") or None)
        if q and not cur.empty:
            ql = q.strip().lower()
            mask = cur["BARCODE"].astype(str).str.lower().str.contains(ql, na=False)
            for c in ("STYLE CODE", "BRAND"):
                if c in cur.columns:
                    mask |= cur[c].astype(str).str.lower().str.contains(ql, na=False)
            cur = cur[mask]
        if cur.empty:
            return st.info("No stock matches.")
        grp = ["BARCODE"] + [c for c in ("STYLE CODE", "BRAND", "PARTY", "DIVISION", "SECTION", "DEPARTMENT") if c in cur.columns]
        g = (cur.groupby(grp, observed=True).agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), MRP=("MRP", "max"))
             .reset_index().sort_values("QTY", ascending=False))
        st.caption(f"{len(g):,} items" + (" — showing top 500" if len(g) > 500 else ""))
        cols = [("Barcode", "BARCODE", "text")]
        for c, lab in (("STYLE CODE", "Style"), ("BRAND", "Brand"), ("PARTY", "Party"), ("DIVISION", "Division"),
                       ("SECTION", "Section"), ("DEPARTMENT", "Department")):
            if c in g.columns:
                cols.append((lab, c, "text"))
        cols += [("MRP", "MRP", "money"), ("Stock qty", "QTY", "qty"), ("Value at cost", "VALUE", "money")]
        panel("Items", html_table(g.head(500), cols))
        st.download_button("Download items (CSV)", g.to_csv(index=False).encode(), "items_stock.csv", "text/csv")
