import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty, fmt_pct
from views import common as cm

VALUE_LABEL, QTY_LABEL = "Purchase value", "Purchase qty"
TABS = ["DAILY", "WTD", "MTD", "YTD", "MONTH", "RANGE", "FESTIVAL", "PARTY-WISE", "TOP VENDORS"]


def _agg(df, cols, by="PARTY"):
    """Sum `cols` ({source: output name}) per `by` (plain text so every report merges cleanly)."""
    out_cols = [by] + list(cols.values())
    if df is None or df.empty or by not in df.columns:
        return pd.DataFrame(columns=out_cols)
    g = (df.assign(**{by: df[by].astype(str)}).groupby(by)[list(cols)].sum()
         .rename(columns=cols).reset_index())
    return g


def _party_table(cur: pd.DataFrame, disp: pd.DataFrame, sold: pd.DataFrame, stock: pd.DataFrame,
                 by: str = "PARTY") -> pd.DataFrame:
    """One row per `by` (party by default; DEPARTMENT for the party detail): purchased, dispatched,
    sold, and what is left in stock. ST = sold / (sold + stock)."""
    if cur is not None and not cur.empty:
        p = (cur.assign(**{by: cur[by].astype(str)}).groupby(by)
             .agg(INVOICES=("RECEIVE_NO", "nunique"), P_QTY=("QTY", "sum"), P_VAL=("VALUE", "sum")).reset_index())
    else:
        p = pd.DataFrame(columns=[by, "INVOICES", "P_QTY", "P_VAL"])
    g = p
    for part in (_agg(disp, {"QTY": "D_QTY", "VALUE": "D_VAL"}, by),
                 _agg(sold, {"QTY": "S_QTY", "VALUE": "S_VAL"}, by),
                 _agg(stock, {"QTY": "STOCK", "VALUE": "STOCK_VAL"}, by)):
        g = g.merge(part, on=by, how="outer")
    num = [c for c in g.columns if c != by]
    g[num] = g[num].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    g = g[(g[["P_QTY", "D_QTY", "S_QTY", "STOCK"]] != 0).any(axis=1)]
    denom = g["S_QTY"] + g["STOCK"]
    g["ST"] = (g["S_QTY"] / denom * 100).where(denom > 0)
    g["SP"] = (g["S_QTY"] / g["P_QTY"] * 100).where(g["P_QTY"] > 0)
    return g.sort_values(["P_VAL", "S_VAL"], ascending=False).reset_index(drop=True)


# -- party detail: design / style-code level (barcode-level data, loaded on demand) --------------
def _txt(s: pd.Series, default: str, upper=False) -> pd.Series:
    out = s.astype("string").str.strip().fillna(default)
    out = out.mask(out == "", default)
    return (out.str.upper() if upper else out).astype(object)


def _item_rows(x, party: str, ctl):
    """Barcode-level frame -> only this party's rows, with the same text clean-up the analysis tables use
    (party upper-cased) and the page's sidebar filters applied."""
    cols = ["BARCODE", "DEPARTMENT", "STYLE CODE", "QTY", "VALUE"]
    if x is None or x.empty or "PARTY" not in x.columns:
        return pd.DataFrame(columns=cols)
    x = x.assign(PARTY=core.clean_party(x["PARTY"]))
    x = ctl.apply_to(x[x["PARTY"] == party])
    if x.empty:
        return pd.DataFrame(columns=cols)
    return pd.DataFrame({
        "BARCODE": x["BARCODE"].astype(str) if "BARCODE" in x.columns else "",
        "DEPARTMENT": _txt(x["DEPARTMENT"], "UNKNOWN"),
        "STYLE CODE": _txt(x["STYLE CODE"], NO_STYLE) if "STYLE CODE" in x.columns else NO_STYLE,
        "QTY": pd.to_numeric(x["QTY"], errors="coerce").fillna(0.0),
        "VALUE": pd.to_numeric(x["VALUE"], errors="coerce").fillna(0.0)})


NO_STYLE = "(no style code)"


def _fill_style(x: pd.DataFrame, *sources) -> pd.DataFrame:
    """The dispatch (DCO) report has no style code, so take it from the same barcode in purchase /
    stock / sale (first one that has it)."""
    if x.empty:
        return x
    lookup = pd.concat([y[y["STYLE CODE"] != NO_STYLE][["BARCODE", "STYLE CODE"]]
                        for y in sources if y is not None and not y.empty], ignore_index=True)
    if lookup.empty:
        return x
    m = lookup.drop_duplicates("BARCODE").set_index("BARCODE")["STYLE CODE"]
    fix = x["STYLE CODE"] == NO_STYLE
    x = x.copy()
    x.loc[fix, "STYLE CODE"] = x.loc[fix, "BARCODE"].map(m).fillna(NO_STYLE)
    return x


def _design_table(pur, disp, sold, stock) -> pd.DataFrame:
    """Department x style code: purchased / dispatched / sold / stock + sale % (sold / (sold + stock))."""
    keys = ["DEPARTMENT", "STYLE CODE"]
    g = None
    for x, q, v in ((pur, "P_QTY", "P_VAL"), (disp, "D_QTY", "D_VAL"),
                    (sold, "S_QTY", "S_VAL"), (stock, "STOCK", "STOCK_VAL")):
        part = (x.groupby(keys)[["QTY", "VALUE"]].sum().rename(columns={"QTY": q, "VALUE": v}).reset_index()
                if not x.empty else pd.DataFrame(columns=keys + [q, v]))
        g = part if g is None else g.merge(part, on=keys, how="outer")
    num = [c for c in g.columns if c not in keys]
    g[num] = g[num].apply(pd.to_numeric, errors="coerce").fillna(0.0)
    g = g[(g[["P_QTY", "D_QTY", "S_QTY", "STOCK"]] != 0).any(axis=1)]
    denom = g["S_QTY"] + g["STOCK"]
    g["ST"] = (g["S_QTY"] / denom * 100).where(denom > 0)
    g["SP"] = (g["S_QTY"] / g["P_QTY"] * 100).where(g["P_QTY"] > 0)
    return g.sort_values(["P_VAL", "S_VAL"], ascending=False).reset_index(drop=True)


def _party_detail(party, row, cur, cur_disp, cur_sale, stock_f, ctl, pick, s, e, label):
    """Everything for ONE party: name + cards, department-wise table, design / style-code table."""
    pn = lambda x: x[x["PARTY"].astype(str) == party] if x is not None and not x.empty else x
    ph(party, f"party detail · {label}", "")
    kpi_card("Purchased", fmt(row["P_VAL"]), f'{fmt_qty(row["P_QTY"])} units', "#1a2024")
    spacer(6)
    kpi_card("Dispatched", fmt(row["D_VAL"]), f'{fmt_qty(row["D_QTY"])} units', "#4c6b8a")
    spacer(6)
    kpi_card("Sold", fmt(row["S_VAL"]), f'{fmt_qty(row["S_QTY"])} units', "#008060")
    spacer(6)
    kpi_card("Stock left", fmt(row["STOCK_VAL"]), f'{fmt_qty(row["STOCK"])} units · at cost', "#c08a3e")
    spacer(6)
    kpi_card("Sale %", fmt_pct(row["ST"]), f'sold ÷ (sold + stock) · sold ÷ purchased {fmt_pct(row["SP"])}', "#6b4c8a")
    spacer(8)

    # department-wise (fast: uses the small analysis tables)
    d = _party_table(pn(cur), pn(cur_disp), pn(cur_sale), pn(stock_f), by="DEPARTMENT")
    panel(f"{party} — department-wise ({len(d)})", html_table(d, [
        ("#", "#", "rank"), ("Department", "DEPARTMENT", "text"),
        ("Purchase qty", "P_QTY", "qty"), ("Purchase value", "P_VAL", "money"),
        ("Dispatch qty", "D_QTY", "qty"), ("Sold qty", "S_QTY", "qty"), ("Net sale", "S_VAL", "money"),
        ("Stock qty", "STOCK", "qty"), ("Stock at cost", "STOCK_VAL", "money"),
        ("Sale %", "ST", "pct"), ("Sold ÷ Purch %", "SP", "pct")]))
    cm.export_buttons({"Departments": d}, f"party_{party[:25]}_departments", "pur_pw_dep")
    spacer(8)

    # design / style code: only when ticked (barcode-level, read month by month for this party only)
    if not st.checkbox("Show design / style-code detail", value=False, key="pur_pw_design_go"):
        return st.caption("Tick the box to see department → design / style-code detail.")
    with st.spinner("Loading design / style-code details…"):
        pur_i = _item_rows(da.items_party("GRC", party, s, e), party, ctl)
        disp_i = _item_rows(da.items_party("DCO", party, s, e), party, ctl)
        sale_i = _item_rows(da.items_party("DSR", party, s, e), party, ctl)
        stk_i = _item_rows(da.items_party("SMR", party), party, ctl)
        if all(x.empty for x in (pur_i, disp_i, sale_i, stk_i)):
            return st.info("No barcode-level rows for this party in this period.")
        # dispatch has no style code of its own: look it up by barcode (purchase of ANY date, then stock, then sale)
        disp_i = _fill_style(disp_i, _item_rows(da.items_party("GRC", party), party, ctl), stk_i, sale_i)
    t = _design_table(pur_i, disp_i, sale_i, stk_i)
    c1, c2 = st.columns(2)
    dep_pick = c1.selectbox("Department", ["All"] + sorted(t["DEPARTMENT"].unique()), key="pur_pw_dep_pick")
    q = c2.text_input("Search design / style code", key="pur_pw_style_q")
    if dep_pick != "All":
        t = t[t["DEPARTMENT"] == dep_pick]
    if q:
        t = t[t["STYLE CODE"].str.contains(q.strip(), case=False, na=False)]
    st.caption(f"{len(t):,} designs" + (" — showing top 500 by purchase value (download for all)" if len(t) > 500 else ""))
    panel(f"{party} — design / style-code wise", html_table(t.head(500), [
        ("#", "#", "rank"), ("Department", "DEPARTMENT", "text"), ("Style code", "STYLE CODE", "text"),
        ("Purchase qty", "P_QTY", "qty"), ("Purchase value", "P_VAL", "money"),
        ("Dispatch qty", "D_QTY", "qty"), ("Sold qty", "S_QTY", "qty"), ("Net sale", "S_VAL", "money"),
        ("Stock qty", "STOCK", "qty"), ("Stock at cost", "STOCK_VAL", "money"),
        ("Sale %", "ST", "pct"), ("Sold ÷ Purch %", "SP", "pct")]))
    st.caption("Sale % = sold ÷ (sold + stock) · Sold ÷ Purch % = sold qty ÷ purchased qty. "
               "Stock is today's snapshot, not limited to the period.")
    cm.export_buttons({"Designs": t}, f"party_{party[:25]}_designs", "pur_pw_des")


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
        pick = st.radio("Period", ["All time", "DAILY", "WTD", "MTD", "YTD", "DATE RANGE"], horizontal=True, key="pur_pp")
        disp_f = ctl.apply_to(da.dispatch())
        s_dt = e_dt = None
        if pick == "All time":
            cur, cur_disp, cur_sale = df, disp_f, sale_f
            label = "all time"
        else:
            if pick == "DATE RANGE":
                days = [x["DATE"] for x in (df, disp_f, sale_f)
                        if x is not None and not x.empty and "DATE" in x.columns]
                lo, hi = min(d.min() for d in days).date(), max(d.max() for d in days).date()
                end_def = min(max(pd.Timestamp(anchor).date(), lo), hi)
                start_def = max(lo, end_def.replace(day=1))
                c1, c2, _ = st.columns([1, 1, 2])
                s_dt = pd.Timestamp(c1.date_input("From", value=start_def, min_value=lo, max_value=hi,
                                                  key=f"pur_pw_from_{end_def}"))
                e_dt = pd.Timestamp(c2.date_input("To", value=end_def, min_value=lo, max_value=hi,
                                                  key=f"pur_pw_to_{end_def}"))
                if s_dt > e_dt:
                    return st.warning("'From' date is after 'To' date.")
            else:
                s_dt, e_dt = core.period_bounds(anchor, pick)
            cur, cur_disp, cur_sale = (core.slice_dates(x, s_dt, e_dt) for x in (df, disp_f, sale_f))
            label = f"{pd.Timestamp(s_dt):%d %b %Y} → {pd.Timestamp(e_dt):%d %b %Y}"
        g = _party_table(cur, cur_disp, cur_sale, stock_f)
        if g.empty:
            st.info("No purchase / dispatch / sale / stock for this period.")
        else:
            party = st.selectbox("Party", ["All parties"] + g["PARTY"].tolist(), key="pur_pw_party",
                                 help="Type to search. Pick a party for its department and design / style-code detail.")
            if party != "All parties":
                _party_detail(party, g[g["PARTY"] == party].iloc[0], cur, cur_disp, cur_sale, stock_f,
                              ctl, pick, s_dt, e_dt, label)
            else:
                # one card below the other
                kpi_card("Purchased", fmt(g["P_VAL"].sum()), f'{fmt_qty(g["P_QTY"].sum())} units', "#1a2024")
                spacer(6)
                kpi_card("Dispatched", fmt(g["D_VAL"].sum()), f'{fmt_qty(g["D_QTY"].sum())} units', "#4c6b8a")
                spacer(6)
                kpi_card("Sold", fmt(g["S_VAL"].sum()), f'{fmt_qty(g["S_QTY"].sum())} units', "#008060")
                spacer(6)
                kpi_card("Stock left", fmt(g["STOCK_VAL"].sum()), f'{fmt_qty(g["STOCK"].sum())} units · at cost', "#c08a3e")
                spacer(6)
                tot_s, tot_k, tot_p = g["S_QTY"].sum(), g["STOCK"].sum(), g["P_QTY"].sum()
                kpi_card("Overall sale %", fmt_pct(tot_s / (tot_s + tot_k) * 100 if tot_s + tot_k else None),
                         f"sold ÷ (sold + stock) · sold ÷ purchased {fmt_pct(tot_s / tot_p * 100 if tot_p else None)}", "#6b4c8a")
                spacer(8)
                panel(f"{len(g)} parties", html_table(g, [
                    ("#", "#", "rank"), ("Party", "PARTY", "text"), ("Invoices", "INVOICES", "qty"),
                    ("Purchase qty", "P_QTY", "qty"), ("Purchase value", "P_VAL", "money"),
                    ("Dispatch qty", "D_QTY", "qty"), ("Dispatch value", "D_VAL", "money"),
                    ("Sold qty", "S_QTY", "qty"), ("Net sale", "S_VAL", "money"),
                    ("Stock qty", "STOCK", "qty"), ("Stock at cost", "STOCK_VAL", "money"),
                    ("Sale %", "ST", "pct"), ("Sold ÷ Purch %", "SP", "pct")]))
                st.caption("Purchase = goods inward (GRC, at rate) · Dispatch = warehouse → stores (DCO, at rate) · "
                           "Sold = store sale (DSR, net) · Stock = current SMR stock at cost (a snapshot, not limited to the period) · "
                           "Sale % = sold ÷ (sold + stock) · Sold ÷ Purch % = sold qty ÷ purchased qty.")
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
        vendors = {"By purchase value": core.with_share(core.group_totals(cur, "PARTY").head(k))}
        if cur_sale is not None and not cur_sale.empty and "PARTY" in cur_sale.columns:
            vendors["By sale contribution"] = core.with_share(core.group_totals(cur_sale, "PARTY").head(k))
        cm.export_buttons(vendors, f"top_vendors_{pick.lower().replace(' ', '_')}", "pur_tv_exp")
