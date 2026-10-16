"""
data_access.py — what the pages call to get analysis-ready DataFrames.
Heavy loads are cached per data *version* (changes when an upload happens),
so normal page clicks never re-read the files.
"""
import pandas as pd
import streamlit as st

import core
import masterstore
from auth.access_control import scope_df

# Only the columns the pages actually use are read from parquet (saves RAM).
USE_COLS = {
    "DSR": ["SITENAME", "BILLDATE", "DIVISION", "SECTION", "DEPARTMENT", "BARCODE", "RSP",
            "COST PRICE", "NETQTY", "NETAMT", "PARTY/SUPPLIER NAME", "STYLE CODE", "BRAND"],
    "GRC": ["OWNER SITE NAME", "GOOD INWARD DATE", "PARTY/SUPPLIER NAME", "DIVISION", "SECTION",
            "DEPARTMENT", "BARCODE", "RATE", "QTY", "RECEIVE_NO", "STYLE CODE", "BRAND"],
    "DCO": ["STOCK DISPATCH FROM", "STORE NAME", "DCO Date", "Barcode", "DIVISION", "DEPARTMENT",
            "SECTION", "Rate", "RSP", "QTY", "DOC NO", "DCO STATUS", "STYLE CODE", "BRAND", "REMARKS"],
    "SMR": ["SITE NAME", "BARCODE", "DIVISION", "SECTION", "DEPARTMENT", "MRP", "COST PRICE",
            "CLOSING", "INWARD DATE", "STYLE CODE", "BRAND", "SNAPSHOT_DATE"],
}


@st.cache_resource(show_spinner="Loading data…", max_entries=2)
def _raw(report: str, version: str) -> pd.DataFrame:
    return masterstore.load_report(report, columns=USE_COLS[report])


@st.cache_resource(show_spinner="Preparing sale data…", max_entries=2)
def _sale(version: str) -> pd.DataFrame:
    return core.prep_sale(_raw("DSR", version))


@st.cache_resource(show_spinner="Preparing purchase data…", max_entries=2)
def _purchase(version: str) -> pd.DataFrame:
    return core.prep_purchase(_raw("GRC", version))


@st.cache_resource(show_spinner="Preparing party lookup…", max_entries=2)
def _lookup(version: str) -> pd.Series:
    return core.barcode_party_lookup(_purchase(version))


@st.cache_resource(show_spinner="Preparing dispatch data…", max_entries=2)
def _dispatch(v_dco: str, v_grc: str, v_dsr: str, v_smr: str) -> pd.DataFrame:
    known = set()
    sale = _sale(v_dsr)
    if not sale.empty:
        known |= set(map(str, sale["STORE"].dropna().unique()))
    smr = _raw("SMR", v_smr)
    if not smr.empty:
        known |= set(map(str, core.clean_store_col(smr["SITE NAME"]).dropna().unique()))
    return core.prep_dispatch(_raw("DCO", v_dco), _lookup(v_grc), sorted(known) or None)


@st.cache_resource(show_spinner="Preparing stock data…", max_entries=2)
def _stock(v_smr: str, v_grc: str) -> pd.DataFrame:
    return core.prep_stock(_raw("SMR", v_smr), _lookup(v_grc))


# public getters (status is one small file; cached 20 s so reruns don't hit storage)
@st.cache_data(ttl=20, show_spinner=False)
def status() -> dict:
    return masterstore.read_status()


def versions() -> dict:
    st_ = status()
    return {r: str(st_.get(r, {}).get("version", "none")) for r in ("DSR", "GRC", "DCO", "SMR")}


def sale() -> pd.DataFrame:
    return scope_df(_sale(versions()["DSR"]))


def purchase() -> pd.DataFrame:
    return _purchase(versions()["GRC"])


def dispatch() -> pd.DataFrame:
    v = versions()
    return scope_df(_dispatch(v["DCO"], v["GRC"], v["DSR"], v["SMR"]))


def stock() -> pd.DataFrame:
    v = versions()
    return scope_df(_stock(v["SMR"], v["GRC"]))


def sale_unscoped() -> pd.DataFrame:
    return _sale(versions()["DSR"])


def clear_caches():
    status.clear()
    for f in (_raw, _sale, _purchase, _lookup, _dispatch, _stock):
        f.clear()
