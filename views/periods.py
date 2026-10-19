"""views/periods.py - one sidebar page per period (YTD / MTD / WTD / MONTH / RANGE / FESTIVAL) on store sale."""
import streamlit as st

import core
import data_access as da
from views import common as cm


def render(kind: str):
    dsr = da.sale()
    if dsr.empty:
        return cm.no_data("No store sale (DSR) data uploaded yet.")
    key = "p_" + kind.lower()
    ctl = cm.page_controls(dsr, key, include_ho_default=False)
    df, anchor, n = ctl.df, ctl.anchor, ctl.top_n
    if df.empty:
        return st.info("Nothing matches these filters.")
    common = dict(entity_col="STORE", entity_label="Store", n=n,
                  value_label="Net sale", qty_label="Units sold")
    if kind in ("YTD", "MTD", "WTD"):
        cm.period_overview(df, anchor, kind, key=key, **common)
    elif kind == "MONTH":
        cm.month_overview(df, key=key, **common)
    elif kind == "RANGE":
        cm.range_overview(df, anchor, key=key, **common)
    elif kind == "FESTIVAL":
        cm.festival_overview(df, key, anchor=anchor, **common)