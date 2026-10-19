"""
auth/access_control.py — who can see which page, and which stores' data.

Role defaults below; a user's `page_access` (text[] in Supabase) can grant
extra pages on top (e.g. give one MANAGEMENT user the Admin page).
"""
import pandas as pd
import streamlit as st

import config
from auth import database as db

# code -> (nav label, roles that see it by default)
PAGES = {
    "00": ("DAILY", {"ADMIN", "MANAGEMENT", "CLUSTER_MANAGER"}),
    "01": ("PURCHASE", {"ADMIN", "MANAGEMENT", "CLUSTER_MANAGER"}),
    "02": ("DISPATCH", {"ADMIN", "MANAGEMENT", "CLUSTER_MANAGER"}),
    "03": ("SALE",     {"ADMIN", "MANAGEMENT", "CLUSTER_MANAGER", "STORE_MANAGER"}),
    "04": ("STOCK",    {"ADMIN", "MANAGEMENT", "CLUSTER_MANAGER", "STORE_MANAGER"}),
    "05": ("UPLOAD",   {"ADMIN", "MANAGEMENT", "SALE_UPDATE"}),
    "06": ("ADMIN",    {"ADMIN"}),
}


def visible_pages():
    role = st.session_state.get("role", "")
    extra = set(st.session_state.get("page_access") or [])
    return [(code, f"{code} · {label}") for code, (label, roles) in PAGES.items()
            if role in roles or code in extra]


def has_page(code: str) -> bool:
    return code in {c for c, _ in visible_pages()}


def scope_df(df: pd.DataFrame, store_col="STORE") -> pd.DataFrame:
    """Row-level scoping: store managers see their store, cluster managers
    their cluster's stores; ADMIN / MANAGEMENT / others see everything."""
    if df is None or df.empty or store_col not in df.columns:
        return df
    role = st.session_state.get("role")
    if role == "STORE_MANAGER":
        code = str(st.session_state.get("store_code") or "").upper()
        return df[df[store_col].astype(str).str.upper() == code]
    if role == "CLUSTER_MANAGER":
        stores = {s.upper() for s in db.stores_in_cluster(st.session_state.get("cluster") or "")}
        return df[df[store_col].astype(str).str.upper().isin(stores)]
    return df
