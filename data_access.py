"""
data_access.py — what the pages call to get analysis-ready DataFrames.

Pages load the small *analysis tables* (aggregated per month at upload time), so
opening the app takes seconds and memory stays small. The barcode-level history is
only read — for the months asked for — by the Items tabs (items() function).
Everything is cached per data *version* (changes when an upload happens).
"""
import pandas as pd
import streamlit as st

import core
import masterstore
from auth.access_control import scope_df

REPORTS = ("DSR", "GRC", "DCO", "SMR")

ITEM_COLS = {
    "GRC": ["GOOD INWARD DATE", "OWNER SITE NAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "BARCODE",
            "RATE", "QTY", "STYLE CODE", "BRAND", "RECEIVE_NO"],
    "DSR": ["BILLDATE", "SITENAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "BARCODE", "RSP",
            "NETQTY", "NETAMT", "STYLE CODE", "BRAND"],
    "DCO": ["DCO Date", "STORE NAME", "REMARKS", "DCO STATUS", "PARTY", "DIVISION", "SECTION", "DEPARTMENT",
            "Barcode", "Rate", "QTY", "STYLE CODE", "BRAND"],
    "SMR": ["SITE NAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "BARCODE", "MRP", "COST PRICE",
            "CLOSING", "STYLE CODE", "BRAND", "SIZE"],
}


# ── status / versions ─────────────────────────────────────────────────────────
@st.cache_data(ttl=20, show_spinner=False)
def status() -> dict:
    return masterstore.read_status()


def versions() -> dict:
    s = status()
    return {r: str(s.get(r, {}).get("version", "none")) for r in REPORTS}


# ── analysis tables ───────────────────────────────────────────────────────────
@st.cache_resource(show_spinner="Opening data…", max_entries=2)
def _analysis(report: str, version: str):
    """(DataFrame, error). Builds the analysis tables once if only barcode-level data exists."""
    try:
        if masterstore.analysis_stale(report):
            masterstore.rebuild_analysis(report)
        return masterstore.load_analysis(report), None
    except Exception as e:                                   # e.g. old master without the party column
        return pd.DataFrame(), f"{report}: {type(e).__name__}: {e}"


@st.cache_resource(show_spinner=False, max_entries=2)
def _registry(v_dsr: str, v_smr: str, v_grc: str) -> dict:
    """One exact spelling per store across reports (DSR spelling wins, then SMR, then GRC)."""
    srcs = []
    for rep, v in (("DSR", v_dsr), ("SMR", v_smr), ("GRC", v_grc)):
        a, _ = _analysis(rep, v)
        srcs.append(a["SITE"] if not a.empty and "SITE" in a.columns else None)
    return core.build_registry(*srcs)


@st.cache_resource(show_spinner="Preparing…", max_entries=2)
def _frame(report: str, v_report: str, v_dsr: str, v_smr: str, v_grc: str) -> pd.DataFrame:
    a, _ = _analysis(report, v_report)
    reg = _registry(v_dsr, v_smr, v_grc)
    fn = {"DSR": core.frame_sale, "GRC": core.frame_purchase, "DCO": core.frame_dispatch,
          "SMR": core.frame_stock}[report]
    return fn(a, reg)


def _get(report: str) -> pd.DataFrame:
    v = versions()
    return _frame(report, v[report], v["DSR"], v["SMR"], v["GRC"])


def problems() -> list:
    """Errors met while opening any report (shown as a banner)."""
    v = versions()
    out = []
    for r in REPORTS:
        err = _analysis(r, v[r])[1]
        if err:
            out.append(err)
    return out


def sale() -> pd.DataFrame:
    return scope_df(_get("DSR"))


def sale_unscoped() -> pd.DataFrame:
    return _get("DSR")


def purchase() -> pd.DataFrame:
    return _get("GRC")


def dispatch() -> pd.DataFrame:
    return scope_df(_get("DCO"))


def stock() -> pd.DataFrame:
    return scope_df(_get("SMR"))


def stock_snapshot():
    a, _ = _analysis("SMR", versions()["SMR"])
    return a["SNAPSHOT"].iloc[0] if not a.empty and "SNAPSHOT" in a.columns else None


# ── barcode-level (only on demand, only the months needed) ────────────────────
@st.cache_resource(show_spinner=False, max_entries=2)
def _pair_map(v_dco: str, v_dsr: str, v_smr: str, v_grc: str) -> pd.DataFrame:
    a, _ = _analysis("DCO", v_dco)
    return core.dispatch_pair_map(a, _registry(v_dsr, v_smr, v_grc)) if not a.empty else pd.DataFrame()


@st.cache_data(ttl=900, max_entries=3, show_spinner="Loading barcode-level data…")
def _items(report: str, start: str, end: str, v_report: str, v_dsr: str, v_smr: str, v_grc: str) -> pd.DataFrame:
    reg = _registry(v_dsr, v_smr, v_grc)
    raw = masterstore.load_items(report, start or None, end or None, ITEM_COLS[report])
    if report == "DCO":
        return core.items_dispatch(raw, reg, _pair_map(v_report, v_dsr, v_smr, v_grc))
    return {"DSR": core.items_sale, "SMR": core.items_stock, "GRC": core.items_purchase}[report](raw, reg)


@st.cache_data(ttl=900, max_entries=24, show_spinner=False)
def _items_party(report: str, party: str, start: str, end: str,
                 v_report: str, v_dsr: str, v_smr: str, v_grc: str) -> pd.DataFrame:
    """Barcode-level rows of ONE party. Reads month by month and keeps only that party's rows
    before moving on, so memory stays small even for 'All time'."""
    reg = _registry(v_dsr, v_smr, v_grc)
    dc = masterstore.REPORTS[report]["date_col"]
    cols = list(ITEM_COLS[report]) + ([dc] if dc and dc not in ITEM_COLS[report] else [])
    parts = masterstore.list_parts(report)
    if dc and (start or end):
        lo = pd.Timestamp(start).strftime("%Y-%m") if start else "0000"
        hi = pd.Timestamp(end).strftime("%Y-%m") if end else "9999"
        parts = [p for p in parts if lo <= p <= hi]
    frames = []
    for p in parts:
        f = masterstore.read_part(report, p, columns=cols)
        if f.empty:
            continue
        if dc and dc in f.columns:
            m = pd.Series(True, index=f.index)
            if start:
                m &= f[dc] >= pd.Timestamp(start)
            if end:
                m &= f[dc] < pd.Timestamp(end).normalize() + pd.Timedelta(days=1)
            f = f[m]
        f = f[core.clean_party(f["PARTY"]) == party]
        if not f.empty:
            frames.append(f)
    if not frames:
        return pd.DataFrame()
    raw = pd.concat(frames, ignore_index=True)
    if report == "DCO":
        return core.items_dispatch(raw, reg, _pair_map(v_report, v_dsr, v_smr, v_grc))
    return {"DSR": core.items_sale, "SMR": core.items_stock, "GRC": core.items_purchase}[report](raw, reg)


def items_party(report: str, party: str, start=None, end=None) -> pd.DataFrame:
    """items() for a single party (party spelled as core.party_key gives it). Light on memory."""
    v = versions()
    df = _items_party(report, party, "" if start is None else pd.Timestamp(start).strftime("%Y-%m-%d"),
                      "" if end is None else pd.Timestamp(end).strftime("%Y-%m-%d"),
                      v[report], v["DSR"], v["SMR"], v["GRC"])
    return df if report == "GRC" else scope_df(df)


def items(report: str, start=None, end=None) -> pd.DataFrame:
    v = versions()
    df = _items(report, "" if start is None else pd.Timestamp(start).strftime("%Y-%m-%d"),
                "" if end is None else pd.Timestamp(end).strftime("%Y-%m-%d"),
                v[report], v["DSR"], v["SMR"], v["GRC"])
    return df if report == "GRC" else scope_df(df)          # purchase (GRC) is not store-scoped, like purchase()


def clear_caches():
    status.clear()
    for f in (_analysis, _registry, _frame, _pair_map, _items, _items_party):
        f.clear()
