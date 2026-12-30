import re

import pandas as pd
import streamlit as st

import core
import data_access as da
from ui import ph, panel, html_table, spacer, kpi_card, fmt, fmt_qty, heat_table
from views import common as cm

TABS = ["OVERVIEW", "FAST MOVING", "SLOW MOVING", "DEAD STOCK", "PARTY-WISE", "AGEING", "ITEMS"]
AGE_ORDER = ["0–30", "31–60", "61–90", "91–180", "181–365", "365+", "No date"]
AGED_BUCKETS = ["181–365", "365+"]          # "aged" = last inward more than 180 days ago
_SIZE_ORDER = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "3XL", "4XL", "FREE", "FREE SIZE"]


def _size_key(s):
    t = str(s).strip().upper()
    if t in _SIZE_ORDER:
        return (1, _SIZE_ORDER.index(t), t)
    m = re.match(r"^(\d+(?:\.\d+)?)", t)
    return (0, float(m.group(1)), t) if m else (2, 0, t)


def _movement(ctl, df, by, days):
    """Per `by` group: stock now vs sold in the last `days` days (ending at the latest sale date)."""
    sale = ctl.apply_to(da.sale())
    my = set(df["STORE"].astype(str).unique())
    if sale is not None and not sale.empty:
        sale = sale[sale["STORE"].astype(str).isin(my)]
    k = (df.assign(**{by: df[by].astype(str)}).groupby(by)[["QTY", "VALUE"]].sum()
         .rename(columns={"QTY": "STOCK", "VALUE": "STOCK_VAL"}))
    if "AGE" in df.columns:
        old = df[df["AGE"].astype(str).isin(AGED_BUCKETS)]
        a = (old.assign(**{by: old[by].astype(str)}).groupby(by)[["QTY", "VALUE"]].sum()
             .rename(columns={"QTY": "AGED_QTY", "VALUE": "AGED_VAL"}))
        k = k.join(a, how="left")
    extra = [c for c in ("AGEQTY", "AGEDAYS") if c in df.columns]      # exact age (needs rebuilt analysis tables)
    if extra:
        k = k.join(df.groupby(df[by].astype(str))[extra].sum(), how="left")
    for c in ("AGED_QTY", "AGED_VAL", "AGEQTY", "AGEDAYS"):
        if c not in k.columns:
            k[c] = 0.0
    k[["AGED_QTY", "AGED_VAL", "AGEQTY", "AGEDAYS"]] = k[["AGED_QTY", "AGED_VAL", "AGEQTY", "AGEDAYS"]].fillna(0.0)
    end = None
    if sale is None or sale.empty:
        m = k.reset_index()
        m["SOLD"] = m["SALE"] = 0.0
    else:
        end = sale["DATE"].max()
        w = core.slice_dates(sale, end - pd.Timedelta(days=days - 1), end)
        s = (w.assign(**{by: w[by].astype(str)}).groupby(by)[["QTY", "VALUE"]].sum()
             .rename(columns={"QTY": "SOLD", "VALUE": "SALE"}))
        m = k.join(s, how="outer").fillna(0.0).reset_index()
    den = m["SOLD"] + m["STOCK"]
    m["ST"] = (m["SOLD"] / den * 100).where(den > 0)
    m["COVER"] = (m["STOCK"] / (m["SOLD"] / days)).where(m["SOLD"] > 0)
    m["AGED_PCT"] = (m["AGED_QTY"] / m["STOCK"] * 100).where(m["STOCK"] > 0)
    m["AVG_AGE"] = (m["AGEDAYS"] / m["AGEQTY"]).where(m["AGEQTY"] > 0)
    return m, end


def _move_kpis(m, days, sel, tot_val, tot_qty):
    """KPI cards for the groups shown in the current tab only (fast / slow / dead)."""
    stock, sv, sold = float(m["STOCK"].sum()), float(m["STOCK_VAL"].sum()), float(m["SOLD"].sum())
    av, aq = float(m["AGED_VAL"].sum()), float(m["AGED_QTY"].sum())
    cover = stock / (sold / days) if sold else None
    share = f" · {sv / tot_val * 100:.1f}% of all stock" if tot_val else ""
    kpi_card(f"{sel.title()} · groups", f"{len(m):,}", "in the table below", "#1a2024")
    spacer(6)
    kpi_card("Stock at cost", fmt(sv), f"{fmt_qty(stock)} units{share}", "#4c6b8a")
    spacer(6)
    kpi_card(f"Sold · last {days}d", fmt_qty(sold), "units", "#4c6b8a")
    spacer(6)
    kpi_card("Sell-through", f"{sold / (sold + stock) * 100:.1f}%" if (sold + stock) else "—",
             "sold ÷ (sold + stock)", "#008060")
    spacer(6)
    aq_, ad_ = float(m["AGEQTY"].sum()), float(m["AGEDAYS"].sum())
    kpi_card("Average stock age", f"{ad_ / aq_:.0f} days" if aq_ else "—",
             "since last inward · qty-weighted" if aq_ else "rebuild analysis tables (Admin) to see this", "#8a5a9b")
    spacer(6)
    kpi_card("Aged stock (180+ days)", fmt(av), f"{av / sv * 100:.1f}% of this stock · {fmt_qty(aq)} units" if sv else "", "#8a5a9b")
    spacer(6)
    kpi_card("Stock cover", f"{cover:.0f} days" if cover else "—", "at this sale rate", "#6a9b5e")
    spacer(6)
    kpi_card("Avg sale / day", fmt_qty(sold / days), "units", "#c08a3e")
    spacer(8)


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
        kpi_card("Total stock", fmt_qty(df["QTY"].sum()), "units", "#1a2024")
        spacer(6)
        kpi_card("Stock at cost", fmt(df["VALUE"].sum()), "cost price × qty", "#4c6b8a")
        spacer(6)
        kpi_card("Stock at MRP", fmt(df["MRPVALUE"].sum()), "MRP × qty", "#c08a3e")
        spacer(6)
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
        sheets = {"Stock by site": g[["STORE", "TYPE", "QTY", "VALUE", "SHARE"]]}
        for c in core.CATEGORY_COLS:
            if c in df.columns:
                sheets[f"By {c.title()}"] = core.with_share(core.group_totals(df, c))
        cm.export_buttons(sheets, "stock_overview", "stk_ov")

    elif sel in ("FAST MOVING", "SLOW MOVING", "DEAD STOCK"):
        ph(sel, "stock now vs sold in the window · sell-through = sold ÷ (sold + stock) · cover = days of stock at current sale rate", "")
        c1, c2, c3 = st.columns(3)
        by = c1.selectbox("Group by", ["PARTY", "DEPARTMENT", "SECTION", "DIVISION", "STORE"], key="mv_by")
        days = int(c2.radio("Window (days)", [30, 60, 90], horizontal=True, key="mv_days"))
        cut = float(c3.number_input("Cut-off: slow below this sell-through %, fast at or above", min_value=1, max_value=90, value=20, step=5, key="mv_cut"))
        m, end = _movement(ctl, df, by, days)
        if end is None:
            return st.info("Upload DSR (sale) data to see movement.")
        st.caption(f"Sale window: {(end - pd.Timedelta(days=days - 1)):%d %b} → {end:%d %b %Y}")
        cols = [("#", "#", "rank"), (by.title(), by, "text"), ("Stock qty", "STOCK", "qty"),
                ("Stock at cost", "STOCK_VAL", "money"), ("Sold qty", "SOLD", "qty"), ("Net sale", "SALE", "money"),
                ("Sell-thru %", "ST", "pct"), ("Cover (days)", "COVER", "qty"),
                ("Avg age (days)", "AVG_AGE", "qty"), ("Aged 180+ qty", "AGED_QTY", "qty"), ("Aged 180+ value", "AGED_VAL", "money"), ("Aged %", "AGED_PCT", "pct")]
        tot_val, tot_qty = float(m["STOCK_VAL"].sum()), float(m["STOCK"].sum())
        if sel == "FAST MOVING":
            t = m[(m["SOLD"] > 0) & (m["ST"] >= cut)].sort_values(["ST", "SOLD"], ascending=False)
        elif sel == "SLOW MOVING":
            t = m[(m["STOCK"] > 0) & (m["SOLD"] > 0) & (m["ST"] < cut)].sort_values("ST")
        else:
            t = m[(m["STOCK"] > 0) & (m["SOLD"] == 0)].sort_values("STOCK_VAL", ascending=False)
        if t.empty:
            st.info(f"No {by.lower()} in {sel.lower()} for these filters / window.")
        else:
            _move_kpis(t, days, sel, tot_val, tot_qty)
        if sel == "FAST MOVING":
            panel(f"{len(t)} fast movers · sell-through {cut:.0f}% or more, highest first", html_table(t, cols))
        elif sel == "SLOW MOVING":
            panel(f"{len(t)} slow movers · selling, but sell-through below {cut:.0f}%", html_table(t, cols))
        else:
            panel(f"{len(t)} with stock and NO sale in {days} days · biggest stock value first", html_table(t, cols))
            if st.checkbox("Barcode-level dead stock (reads item data, slower)", key="stk_dead_go"):
                s0, e0 = end - pd.Timedelta(days=days - 1), end
                it_k = ctl.apply_to(da.items("SMR"))
                it_s = ctl.apply_to(da.items("DSR", s0, e0))
                my = set(df["STORE"].astype(str).unique())
                it_k = it_k[it_k["STORE"].astype(str).isin(my)] if not it_k.empty else it_k
                sold_bc = set(it_s["BARCODE"].astype(str)) if it_s is not None and not it_s.empty else set()
                dead = it_k[~it_k["BARCODE"].astype(str).isin(sold_bc)]
                g = (dead.groupby("BARCODE", observed=True).agg(QTY=("QTY", "sum"), VALUE=("VALUE", "sum"), MRP=("MRP", "max"))
                     .reset_index().sort_values("VALUE", ascending=False))
                g["BARCODE"] = g["BARCODE"].astype(str)
                st.caption(f"{len(g):,} dead barcodes" + (" — showing top 500" if len(g) > 500 else ""))
                panel("Dead barcodes (in stock, not sold in the window)", html_table(g.head(500), [
                    ("Barcode", "BARCODE", "text"), ("MRP", "MRP", "money"), ("Stock qty", "QTY", "qty"),
                    ("Stock at cost", "VALUE", "money")]))
                cm.export_buttons({"Dead barcodes": g}, "dead_stock_barcodes", "stk_dead")
        if "AGE" in df.columns and not t.empty:
            spacer(8)
            top = t[by].astype(str).head(15).tolist()
            sub = df[df[by].astype(str).isin(top)]
            pv = (sub.assign(**{by: sub[by].astype(str), "AGE": sub["AGE"].astype(str)})
                  .pivot_table(index=by, columns="AGE", values="QTY", aggfunc="sum", fill_value=0, observed=True))
            pv = pv[[c for c in AGE_ORDER if c in pv.columns]]
            pv["TOTAL"] = pv.sum(axis=1)
            panel(f"Stock ageing of these {sel.lower()} (top 15 {by.lower()}s, qty by days since last inward)",
                  heat_table(pv.sort_values("TOTAL", ascending=False), money=False))
        cm.export_buttons({sel.title(): t}, f"stock_{sel.lower().replace(' ', '_')}", "stk_mv")

    elif sel == "PARTY-WISE":
        ph("PARTY-WISE STOCK", "party → size-wise and design-wise pcs → pick size / design to see stores", "")
        tot = df.assign(PARTY=df["PARTY"].astype(str)).groupby("PARTY")["QTY"].sum().sort_values(ascending=False)
        q = st.text_input("Search party", key="stk_pw_q")
        if q:
            tot = tot[tot.index.str.contains(q.strip(), case=False, na=False)]
        st.caption(f"{len(tot)} parties" + (" — showing top 50 by stock (use search for others)" if len(tot) > 50 else ""))
        tot = tot.head(50)
        it = da.items("SMR")
        has_detail = it is not None and not it.empty and "SIZE" in it.columns and "STYLE CODE" in it.columns
        by_party = {}
        if has_detail:
            it = it.assign(PARTY=it["PARTY"].astype(str), STORE=it["STORE"].astype(str),
                           SIZE=it["SIZE"].astype(str), **{"STYLE CODE": it["STYLE CODE"].astype(str)})
            by_party = {p: g for p, g in it[it["PARTY"].isin(tot.index)].groupby("PARTY")}
        for i, (party, qty) in enumerate(tot.items()):
            with st.expander(f"{party} — {fmt_qty(qty)} pcs"):
                if not has_detail:
                    st.info("No SIZE / design data yet. Re-upload the latest SOH file (Upload → SMR).")
                    continue
                g = by_party.get(party)
                if g is None or g.empty:
                    st.info("No stock for this party.")
                    continue
                by_size = g.groupby("SIZE")["QTY"].sum()
                by_size = by_size.reindex(sorted(by_size.index, key=_size_key)).reset_index()
                by_design = g.groupby("STYLE CODE")["QTY"].sum().sort_values(ascending=False).reset_index()
                c1, c2 = st.columns(2)
                c1.markdown("**Size-wise pcs**")
                c1.dataframe(by_size.rename(columns={"QTY": "PCS"}), hide_index=True, width="stretch")
                c2.markdown(f"**Design-wise pcs** ({len(by_design)} designs)")
                c2.dataframe(by_design.rename(columns={"QTY": "PCS"}), hide_index=True, width="stretch", height=250)
                s1, s2 = st.columns(2)
                s_opts = {r["SIZE"]: f"{r['SIZE']}  ({fmt_qty(r['QTY'])})" for _, r in by_size.iterrows()}
                size_pick = s1.selectbox("Size", ["All"] + list(s_opts), key=f"stk_pw_size_{i}",
                                         format_func=lambda k, d=s_opts: "All" if k == "All" else d[k])
                d_opts = {r["STYLE CODE"]: f"{r['STYLE CODE']}  ({fmt_qty(r['QTY'])})" for _, r in by_design.iterrows()}
                design_pick = s2.selectbox("Design", ["All"] + list(d_opts), key=f"stk_pw_design_{i}",
                                           format_func=lambda k, d=d_opts: "All" if k == "All" else d[k])
                if size_pick == "All" and design_pick == "All":
                    st.caption("Pick a size and/or a design to see the breakdown and which stores have it.")
                    continue
                x = g
                if size_pick != "All":
                    x = x[x["SIZE"] == size_pick]
                if design_pick != "All":
                    x = x[x["STYLE CODE"] == design_pick]
                if x.empty:
                    st.info("No stock for this combination.")
                    continue
                label = " · ".join(v for v in (None if size_pick == "All" else f"size {size_pick}",
                                               None if design_pick == "All" else f"design {design_pick}") if v)
                grand = float(x["QTY"].sum())
                st.markdown(f"**{label}** — grand total **{fmt_qty(grand)} pcs** in {x['STORE'].nunique()} stores")

                def _with_total(t):
                    t = t.copy()
                    t.loc["GRAND TOTAL"] = t.sum()
                    return t

                if design_pick != "All" and size_pick == "All":
                    # design picked → size-wise pcs of that design, then stores x size
                    sz = x.groupby("SIZE")["QTY"].sum()
                    sz = sz.reindex(sorted(sz.index, key=_size_key)).to_frame("PCS")
                    st.markdown(f"**Design {design_pick} · size-wise pcs**")
                    st.markdown(heat_table(_with_total(sz), money=False), unsafe_allow_html=True)
                    pv = x.pivot_table(index="STORE", columns="SIZE", values="QTY", aggfunc="sum", fill_value=0)
                    pv = pv[sorted(pv.columns, key=_size_key)]
                elif size_pick != "All" and design_pick == "All":
                    # size picked → design numbers in that size, then stores
                    dz = x.groupby("STYLE CODE")["QTY"].sum().sort_values(ascending=False).to_frame("PCS")
                    st.markdown(f"**Size {size_pick} · design-wise pcs** ({len(dz)} designs)")
                    st.markdown(heat_table(_with_total(dz), money=False), unsafe_allow_html=True)
                    pv = x.groupby("STORE")["QTY"].sum().to_frame("PCS")
                else:
                    pv = x.groupby("STORE")["QTY"].sum().to_frame("PCS")
                pv["TOTAL"] = pv.sum(axis=1)
                pv = pv[pv["TOTAL"] != 0].sort_values("TOTAL", ascending=False)
                st.markdown(f"**Stores with {label}** — {len(pv)} stores")
                st.markdown(heat_table(_with_total(pv), money=False), unsafe_allow_html=True)
                cm.export_buttons({"Stores": pv.reset_index()}, f"party_stock_stores_{i}", f"stk_pw_exp{i}",
                                  title=f"{party} - Stock by store", subtitle=label)
        g_all = core.with_share(core.group_totals(df, "PARTY"))
        g_all["PARTY"] = g_all["PARTY"].astype(str)
        cm.export_buttons({"Party stock": g_all}, "party_stock", "stk_pty")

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
        cm.export_buttons({"Age buckets": t.drop(columns=["o"]),
                           f"Top 15 {by.lower()}s by age": pv.sort_values("TOTAL", ascending=False).reset_index()},
                          "stock_ageing", "stk_age_exp")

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
        cm.export_buttons({"Items": g[[c for _, c in cols]]}, "items_stock", "stk_it_exp",
                          title="Item-wise Stock", subtitle=st_pick)
