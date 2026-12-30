import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, fmt, heat_table
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Net sale", "Units sold"
TABS = ["DAILY", "WTD", "MTD", "YTD", "MONTH", "RANGE", "FESTIVAL", "STORE-WISE", "MATRIX", "TRENDS", "ITEMS"]


def export(sheets, title, subtitle, filename, key):
    """CSV + Excel + PDF buttons."""
    names = {"VALUE": VALUE_LABEL, "QTY": QTY_LABEL, "LY_VAL": "LY sale",
             "GROWTH": "Growth vs LY", "AVG_VALUE": "Average / day"}
    cm.export_buttons(sheets, filename, key, title=title, subtitle=subtitle, names=names)


def render():
    ph("SALE", "Store sale (DSR) — division / section / department / party, exact store names", "03")
    dsr = da.sale()
    if dsr.empty:
        return cm.no_data("No store sale (DSR) data uploaded yet.")
    ctl = cm.page_controls(dsr, "sal", include_ho_default=False)
    df, anchor, n = ctl.df, ctl.anchor, ctl.top_n
    if df.empty:
        return st.info("Nothing matches these filters.")

    sel = cm.tab_bar(TABS, "sal_tab")
    common = dict(entity_col="STORE", entity_label="Store", n=n, value_label=VALUE_LABEL, qty_label=QTY_LABEL)
    if sel in core.PERIODS:
        cur = cm.period_overview(df, anchor, sel, key="sal_" + sel.lower(), **common)
        if not cur.empty and "COST" in cur.columns:
            v, c = float(cur["VALUE"].sum()), float(cur["COST"].sum())
            if v:
                st.caption(f"Gross margin on cost (net sale − cost): {fmt(v - c)} · {(v - c) / v * 100:.1f}%")

    elif sel == "MONTH":
        cm.month_overview(df, key="sal_month", **common)

    elif sel == "RANGE":
        cm.range_overview(df, key="sal_range", **common)

    elif sel == "FESTIVAL":
        cm.festival_overview(df, "sal", anchor=anchor, **common)

    elif sel == "STORE-WISE":
        ph("STORE-WISE SALE", "with growth vs last year where last-year data exists", "")
        pick = st.radio("Period", core.PERIODS, horizontal=True, index=2, key="sal_sw")
        s, e = core.period_bounds(anchor, pick)
        ls, le = core.last_year_bounds(s, e)
        cur = core.group_totals(core.slice_dates(df, s, e), "STORE")
        ly = core.group_totals(core.slice_dates(df, ls, le), "STORE").rename(columns={"VALUE": "LY_VAL", "QTY": "LY_QTY"})
        for f in (cur, ly):
            f["STORE"] = f["STORE"].astype(str)
        m = cur.merge(ly, on="STORE", how="left")
        m = core.with_share(m)
        m["GROWTH"] = [core.growth(a, b) if pd.notna(b) and b else None for a, b in zip(m["VALUE"], m["LY_VAL"])]
        cols = [("#", "#", "rank"), ("Store", "STORE", "text"), ("Units", "QTY", "qty"),
                ("Net sale", "VALUE", "money"), ("Share", "SHARE", "share"),
                ("LY sale", "LY_VAL", "money"), ("Growth vs LY", "GROWTH", "pct")]
        panel(f"{len(m)} stores · {s:%d %b} – {e:%d %b %Y}", html_table(m, cols))
        export({"Store-wise": m[["STORE", "QTY", "VALUE", "SHARE", "LY_VAL", "GROWTH"]]},
                   "Store-wise Sale", f"{s:%d %b %Y} to {e:%d %b %Y}", "store_wise_sale", "sal_sw_pdf")

    elif sel == "MATRIX":
        ph("STORE × CATEGORY MATRIX", "which store sells what — darker green = bigger", "")
        c1, c2, c3 = st.columns(3)
        pick = c1.radio("Period", core.PERIODS, horizontal=True, index=2, key="sal_mx_p")
        dim = c2.radio("Columns", ["SECTION", "DEPARTMENT", "DIVISION", "PARTY"], horizontal=True, key="sal_mx_c")
        metric = c3.radio("Show", ["VALUE", "QTY"], horizontal=True, key="sal_mx_m")
        cur = core.slice_dates(df, *core.period_bounds(anchor, pick))
        if cur.empty:
            st.info("No data in this period.")
        else:
            pv = core.pivot_matrix(cur, "STORE", dim, metric, max_cols=15)
            pv.index = pv.index.astype(str)
            panel(f"{len(pv)} stores × top {pv.shape[1] - 1} {dim.lower()}s", heat_table(pv, money=(metric == "VALUE")))
            export({f"Store x {dim.title()}": pv.rename_axis("STORE").reset_index()},
                       "Store x Category Matrix", f"{pick} | {metric}", "store_matrix", "sal_mx_pdf")

    elif sel == "TRENDS":
        ph("TRENDS", "daily sale with 7-day average, and which weekday sells most", "")
        lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
        c1, c2, c3 = st.columns(3)
        d_from = c1.date_input("From", value=max(lo, (pd.Timestamp(hi) - pd.Timedelta(days=59)).date()),
                               min_value=lo, max_value=hi, key=f"sal_tr_from_{hi}")
        d_to = c2.date_input("To", value=hi, min_value=lo, max_value=hi, key=f"sal_tr_to_{hi}")
        metric = c3.radio("Show", ["VALUE", "QTY"], horizontal=True, key="sal_tr_m")
        cur = core.slice_dates(df, pd.Timestamp(d_from), pd.Timestamp(d_to))
        if cur.empty:
            st.info("No data in this range.")
        else:
            daily = cur.groupby("DATE")[metric].sum()
            daily = daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), freq="D"), fill_value=0)
            chart = pd.DataFrame({metric.title(): daily, "7-day average": daily.rolling(7, min_periods=1).mean()})
            st.line_chart(chart, height=300)
            w = core.weekday_table(cur.assign(VALUE=cur[metric]))
            w["SHARE"] = w["AVG_VALUE"] / w["AVG_VALUE"].sum() * 100 if w["AVG_VALUE"].sum() else 0.0
            panel("Average per weekday", html_table(w, [("Weekday", "WEEKDAY", "text"),
                                                         ("Average / day", "AVG_VALUE", "money" if metric == "VALUE" else "qty"),
                                                         ("Days counted", "DAYS", "qty"), ("Share", "SHARE", "share")],
                                                   max_height=False))
            export({"Average per weekday": w[["WEEKDAY", "AVG_VALUE", "DAYS", "SHARE"]],
                        "Daily": daily.rename_axis("DATE").reset_index()},
                       "Sale Trends", f"{d_from:%d %b %Y} to {d_to:%d %b %Y}", "sale_trends", "sal_tr_pdf")

    elif sel == "ITEMS":
        ph("ITEMS", "barcode / style / brand — reads barcode-level data for the dates chosen", "")
        lo, hi = df["DATE"].min().date(), df["DATE"].max().date()
        c1, c2, c3 = st.columns(3)
        d_from = c1.date_input("From", value=max(lo, pd.Timestamp(anchor).replace(day=1).date()),
                               min_value=lo, max_value=hi, key=f"sal_it_from_{hi}")
        d_to = c2.date_input("To", value=hi, min_value=lo, max_value=hi, key=f"sal_it_to_{hi}")
        stores = ["All stores"] + sorted(df["STORE"].astype(str).unique())
        st_pick = c3.selectbox("Store", stores, key="sal_it_store")
        q = st.text_input("Search barcode / style / brand", key="sal_it_q")
        if not st.checkbox("Load barcode-level data for these dates", value=False, key="sal_it_go",
                           help="Reads only the months in the range. First load takes a few seconds."):
            return st.caption("Tick the box to load.")
        cur = core.apply_filters(da.items("DSR", d_from, d_to), ctl.division, ctl.section, ctl.department,
                                 include_ho=False, stores=[st_pick] if st_pick != "All stores" else None,
                                 parties=st.session_state.get("sal_parties") or None)
        if q and not cur.empty:
            ql = q.strip().lower()
            mask = cur["BARCODE"].astype(str).str.lower().str.contains(ql, na=False)
            for c in ("STYLE CODE", "BRAND"):
                if c in cur.columns:
                    mask |= cur[c].astype(str).str.lower().str.contains(ql, na=False)
            cur = cur[mask]
        if cur.empty:
            return st.info("No sale for these dates / filters.")
        grp = ["BARCODE"] + [c for c in ("STYLE CODE", "BRAND", "PARTY", "DIVISION", "SECTION", "DEPARTMENT") if c in cur.columns]
        g = (cur.groupby(grp, observed=True).agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), RSP=("RSP", "max"))
             .reset_index().sort_values("VALUE", ascending=False))
        st.caption(f"{len(g):,} items" + (" — showing top 500" if len(g) > 500 else ""))
        cols = [("Barcode", "BARCODE", "text")]
        for c, lab in (("STYLE CODE", "Style"), ("BRAND", "Brand"), ("PARTY", "Party"), ("DIVISION", "Division"),
                       ("SECTION", "Section"), ("DEPARTMENT", "Department")):
            if c in g.columns:
                cols.append((lab, c, "text"))
        cols += [("RSP", "RSP", "money"), ("Units", "QTY", "qty"), ("Net sale", "VALUE", "money")]
        panel("Items", html_table(g.head(500), cols))
        pdf_cols = [c for _, c in cols]
        export({"Items": g[pdf_cols]},
                   "Item-wise Sale", f"{d_from:%d %b %Y} to {d_to:%d %b %Y} | {st_pick}",
                   "items_sale", "sal_it_pdf")
