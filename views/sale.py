import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty, gp_pill
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Net sale", "Units sold"
TABS = ["DAILY", "WTD", "MTD", "YTD", "RANGE", "FESTIVAL", "STORE-WISE", "PARTY-WISE", "ITEMS"]


def render():
    ph("SALE", "Store sale (DSR) — barcode level, division / section / department", "03")
    dsr = da.sale()
    if dsr.empty:
        return cm.no_data("No store sale (DSR) data uploaded yet.")
    ctl = cm.page_controls(dsr, "sal", include_ho_default=False)
    df, anchor, n = ctl.df, ctl.anchor, ctl.top_n
    if df.empty:
        return st.info("Nothing matches these filters.")

    sel = cm.tab_bar(TABS, "sal_tab")
    if sel in core.PERIODS or sel == "RANGE":
        kw = dict(entity_col="STORE", entity_label="Store", n=n,
                  value_label=VALUE_LABEL, qty_label=QTY_LABEL, key="sal")
        cur = (cm.range_overview(df, anchor, **kw) if sel == "RANGE"
               else cm.period_overview(df, anchor, sel, **kw))
        if not cur.empty and "COST" in cur.columns:
            v, c = float(cur["VALUE"].sum()), float(cur["COST"].sum())
            if v:
                st.caption(f"Gross margin on cost (net sale − cost): {fmt(v - c)} · {(v - c) / v * 100:.1f}%")

    elif sel == "FESTIVAL":
        cm.festival_overview(df, "sal", entity_col="STORE", entity_label="Store", n=n,
                             value_label=VALUE_LABEL, qty_label=QTY_LABEL, anchor=anchor)

    elif sel == "STORE-WISE":
        ph("STORE-WISE SALE", "with growth vs last year where last-year data exists", "")
        pick = st.radio("Period", core.PERIODS, horizontal=True, index=2, key="sal_sw")
        s, e = core.period_bounds(anchor, pick)
        ls, le = core.last_year_bounds(s, e)
        cur = core.group_totals(core.slice_dates(df, s, e), "STORE")
        ly = core.group_totals(core.slice_dates(df, ls, le), "STORE").rename(columns={"VALUE": "LY_VAL", "QTY": "LY_QTY"})
        m = cur.merge(ly, on="STORE", how="left")
        m["STORE"] = m["STORE"].astype(str)
        m = core.with_share(m)
        m["GROWTH"] = [core.growth(a, b) if pd.notna(b) and b else None for a, b in zip(m["VALUE"], m["LY_VAL"])]
        cols = [("#", "#", "rank"), ("Store", "STORE", "text"), ("Units", "QTY", "qty"),
                ("Net sale", "VALUE", "money"), ("Share", "SHARE", "share"),
                ("LY sale", "LY_VAL", "money"), ("Growth vs LY", "GROWTH", "pct")]
        panel(f"{len(m)} stores · {s:%d %b} – {e:%d %b %Y}", html_table(m, cols))
        cm.export_buttons({"Store-wise": m.drop(columns=["SHARE"])}, f"store_wise_sale_{pick.lower()}", "sal_sw")

    elif sel == "PARTY-WISE":
        ph("PARTY-WISE SALE", "sale, margin and sell-through per party (party = DSR sub category)", "")
        if "PARTY" not in df.columns:
            st.info("This DSR has no party column. Re-upload the DSR with the SUB CATEGORY column.")
        else:
            pick = st.radio("Period", core.PERIODS + ["All time"], horizontal=True, index=2, key="sal_pw")
            if pick == "All time":
                cur, ly = df, None
            else:
                s, e = core.period_bounds(anchor, pick)
                cur = core.slice_dates(df, s, e)
                ly = core.slice_dates(df, *core.last_year_bounds(s, e))
            if cur.empty:
                st.info("No sale in this period.")
            else:
                g = (cur.groupby("PARTY", observed=True)
                     .agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), COST=("COST", "sum")).reset_index())
                g["PARTY"] = g["PARTY"].astype(str)
                g["MARGIN"] = ((g["VALUE"] - g["COST"]) / g["VALUE"] * 100).where(g["VALUE"] > 0)
                stock_f = ctl.apply_to(da.stock())
                if stock_f is not None and not stock_f.empty and "PARTY" in stock_f.columns:
                    k = stock_f.groupby("PARTY", observed=True)["QTY"].sum().rename("STOCK").reset_index()
                    k["PARTY"] = k["PARTY"].astype(str)
                    g = g.merge(k, on="PARTY", how="left")
                else:
                    g["STOCK"] = 0.0
                g["STOCK"] = g["STOCK"].fillna(0.0)
                denom = g["QTY"] + g["STOCK"]
                g["ST"] = (g["QTY"] / denom * 100).where(denom > 0)
                if ly is not None and not ly.empty:
                    l = ly.groupby("PARTY", observed=True)["VALUE"].sum().rename("LY_VAL").reset_index()
                    l["PARTY"] = l["PARTY"].astype(str)
                    g = g.merge(l, on="PARTY", how="left")
                    g["GROWTH"] = [core.growth(a, b) if pd.notna(b) and b else None
                                   for a, b in zip(g["VALUE"], g["LY_VAL"])]
                else:
                    g["LY_VAL"], g["GROWTH"] = None, None
                g = core.with_share(g.sort_values("VALUE", ascending=False)).reset_index(drop=True)
                panel(f"{len(g)} parties · {pick}", html_table(g, [
                    ("#", "#", "rank"), ("Party", "PARTY", "text"), ("Units", "QTY", "qty"),
                    ("Net sale", "VALUE", "money"), ("Share", "SHARE", "share"),
                    ("Margin %", "MARGIN", "pct"), ("Stock now", "STOCK", "qty"),
                    ("Sell-thru %", "ST", "pct"), ("LY sale", "LY_VAL", "money"),
                    ("Growth vs LY", "GROWTH", "pct")]))
                st.caption("Margin = (net sale − cost) ÷ net sale · Stock now = current SMR stock tied to the party "
                           "via the barcode's latest purchase · Sell-thru = sold ÷ (sold + stock).")
                cm.export_buttons({"Party-wise": g.drop(columns=["SHARE"])},
                                  f"party_wise_sale_{pick.lower().replace(' ', '_')}", "sal_pw")

    elif sel == "ITEMS":
        ph("ITEMS", "search a barcode / style / brand — sale in the selected period", "")
        pick = st.radio("Period", core.PERIODS + ["All time"], horizontal=True, index=2, key="sal_it")
        cur = df if pick == "All time" else core.slice_dates(df, *core.period_bounds(anchor, pick))
        stores = ["All stores"] + sorted(cur["STORE"].astype(str).unique()) if not cur.empty else ["All stores"]
        c1, c2 = st.columns(2)
        st_pick = c1.selectbox("Store", stores, key="sal_it_store")
        q = c2.text_input("Search barcode / style / brand", key="sal_it_q")
        if st_pick != "All stores":
            cur = cur[cur["STORE"].astype(str) == st_pick]
        if q:
            ql = q.strip().lower()
            mask = cur["BARCODE"].astype(str).str.lower().str.contains(ql, na=False)
            for c in ("STYLE CODE", "BRAND"):
                if c in cur.columns:
                    mask |= cur[c].astype(str).str.lower().str.contains(ql, na=False)
            cur = cur[mask]
        grp = ["BARCODE"] + [c for c in ("STYLE CODE", "BRAND", "DIVISION", "SECTION", "DEPARTMENT") if c in cur.columns]
        g = (cur.groupby(grp, observed=True).agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), RSP=("RSP", "max"))
             .reset_index().sort_values("VALUE", ascending=False))
        st.caption(f"{len(g):,} items" + (" — showing top 500" if len(g) > 500 else ""))
        cols = [("Barcode", "BARCODE", "text")]
        for c, lab in (("STYLE CODE", "Style"), ("BRAND", "Brand"), ("DIVISION", "Division"),
                       ("SECTION", "Section"), ("DEPARTMENT", "Department")):
            if c in g.columns:
                cols.append((lab, c, "text"))
        cols += [("RSP", "RSP", "money"), ("Units", "QTY", "qty"), ("Net sale", "VALUE", "money")]
        panel("Items", html_table(g.head(500), cols))
        cm.export_buttons({"Items": g}, "sale_items", "sal_items")
