import pandas as pd
import streamlit as st

import config
import core
import data_access as da
import masterstore
from auth import database as db
from auth.access_control import PAGES
from auth.auth_manager import hash_password, MIN_PASSWORD_LEN
from ui import ph, panel, html_table
from views import common as cm

TABS = ["DATA & BACKUPS", "USERS", "STORES", "AUDIT LOGS", "ACTIVE SESSIONS"]
PAGE_CODES = {code: label for code, (label, _) in PAGES.items()}


def _data_tab():
    status = masterstore.read_status()
    st.markdown("**Loaded data**")
    for r, title in config.REPORT_TITLES.items():
        s = status.get(r, {})
        with st.expander(f"{title} — {s.get('rows', 0):,} rows · {s.get('min_date', '—')} → {s.get('max_date', '—')}"):
            st.caption(f"Last upload: {s.get('last_upload', '—')} by {s.get('uploaded_by', '—')}")
            parts = s.get("parts", {})
            if parts:
                st.dataframe(pd.DataFrame([{"month file": k, "rows": v["rows"]} for k, v in parts.items()]),
                             width="stretch", hide_index=True)
            backups = masterstore.list_backups(r)
            st.caption(f"{len(backups)} backup file(s) kept (newest {config.KEEP_BACKUPS} per month file).")
            if backups:
                pick = st.selectbox("Restore a backup", ["—"] + sorted(backups, reverse=True), key=f"rb_{r}")
                if pick != "—" and st.button(f"Restore {pick}", key=f"rbbtn_{r}"):
                    masterstore.restore_backup(r, pick)
                    da.clear_caches()
                    st.success("Restored. (The file it replaced was backed up first.)")
    st.markdown("**Analysis tables** (the small summaries every page reads)")
    st.caption("They are rebuilt automatically on every upload. Use this only after loading barcode-level data "
               "some other way (e.g. convert_historical.py --local) or if a page says a table is missing.")
    if st.button("Rebuild analysis tables from barcode-level history"):
        bar = st.progress(0.0, text="Starting…")
        reports = list(config.REPORT_TITLES)
        for i, r in enumerate(reports):
            masterstore.rebuild_analysis(r, progress=lambda f, label, i=i: bar.progress(
                (i + f) / len(reports), text=f"Building {label}"))
        da.clear_caches()
        bar.progress(1.0, text="Done")
        st.success("Analysis tables rebuilt.")
    if st.button("Refresh caches"):
        da.clear_caches()
        st.success("Caches cleared.")


def _users_tab():
    users = db.list_users()
    df = pd.DataFrame(users)
    if not df.empty:
        show = df[["username", "role", "store_code", "cluster", "email", "is_active", "page_access"]].copy()
        show["page_access"] = show["page_access"].apply(lambda x: ", ".join(x or []))
        st.dataframe(show, width="stretch", hide_index=True)

    st.markdown("**Add user**")
    with st.form("add_user", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        u = c1.text_input("Username")
        pw = c2.text_input("Password", type="password", help=f"min {MIN_PASSWORD_LEN} characters")
        role = c3.selectbox("Role", config.ROLES)
        c4, c5, c6 = st.columns(3)
        store = c4.text_input("Store code (store managers)")
        cluster = c5.text_input("Cluster (cluster managers)")
        email = c6.text_input("Email")
        extra = st.multiselect("Extra pages (on top of the role)", list(PAGE_CODES),
                               format_func=lambda c: f"{c} · {PAGE_CODES[c]}")
        if st.form_submit_button("Create user", type="primary"):
            if not u.strip() or len(pw) < MIN_PASSWORD_LEN:
                st.error(f"Username required and password must be at least {MIN_PASSWORD_LEN} characters.")
            elif db.get_user(u):
                st.error("That username already exists.")
            else:
                db.create_user(u, hash_password(pw), role, store, cluster, email, extra)
                st.success(f"User '{u.strip().lower()}' created.")
                st.rerun()

    if users:
        st.markdown("**Edit user**")
        names = [x["username"] for x in users]
        who = st.selectbox("User", names, key="edit_user")
        cur = next(x for x in users if x["username"] == who)
        c1, c2, c3 = st.columns(3)
        role = c1.selectbox("Role", config.ROLES, index=config.ROLES.index(cur["role"]) if cur["role"] in config.ROLES else 0, key="eu_role")
        active = c2.checkbox("Active", value=bool(cur.get("is_active", True)), key="eu_active")
        extra = c3.multiselect("Extra pages", list(PAGE_CODES), default=[c for c in (cur.get("page_access") or []) if c in PAGE_CODES],
                               format_func=lambda c: f"{c} · {PAGE_CODES[c]}", key="eu_extra")
        c4, c5, c6 = st.columns(3)
        store = c4.text_input("Store code", value=cur.get("store_code") or "", key="eu_store")
        cluster = c5.text_input("Cluster", value=cur.get("cluster") or "", key="eu_cluster")
        email = c6.text_input("Email", value=cur.get("email") or "", key="eu_email")
        b1, b2 = st.columns([1, 3])
        if b1.button("Save changes", type="primary"):
            if who == st.session_state.get("username") and (role != "ADMIN" or not active):
                st.error("You can't remove your own admin access or deactivate yourself.")
            else:
                db.update_user(who, role=role, is_active=active, page_access=extra,
                               store_code=store or None, cluster=cluster or None, email=email or None)
                st.success("Saved.")
                st.rerun()
        with st.expander("Reset password / delete"):
            npw = st.text_input("New password", type="password", key="eu_pw")
            if st.button("Reset password"):
                if len(npw) < MIN_PASSWORD_LEN:
                    st.error(f"Minimum {MIN_PASSWORD_LEN} characters.")
                else:
                    db.update_user(who, password_hash=hash_password(npw))
                    st.success("Password updated.")
            if st.button("Delete user", disabled=(who == st.session_state.get("username"))):
                db.delete_user(who)
                st.success("Deleted.")
                st.rerun()


def _stores_tab():
    st.caption("Store master. 'Sync from data' adds any store seen in the uploaded reports (it never overwrites "
               "what you already edited). Cluster / area / SFT / rent / opening date are filled here by hand.")
    if st.button("Sync stores from data"):
        names = set()
        for getter in (da.sale_unscoped, da.dispatch, da.stock):
            d = getter()
            if not d.empty and "STORE" in d.columns:
                names |= {str(s) for s in d["STORE"].dropna().unique()}
        rows = [{"store_code": n, "store_name": n} for n in sorted(names)
                if not core.is_warehouse(n) and n not in core.NON_STORE and not n.startswith("EXHIBITION")]
        added = db.add_stores(rows)
        st.success(f"{added} new store(s) added, {len(rows) - added} already existed.")
    stores = db.list_stores()
    if not stores:
        return st.info("No stores yet — click 'Sync stores from data' after the first upload.")
    df = pd.DataFrame(stores)
    for c in ("store_code", "store_name", "cluster", "area", "sft", "opening_date", "rent"):
        if c not in df.columns:
            df[c] = None
    df["opening_date"] = pd.to_datetime(df["opening_date"], errors="coerce").dt.date
    df = df[["store_code", "store_name", "cluster", "area", "sft", "opening_date", "rent"]]
    edited = st.data_editor(
        df, width="stretch", hide_index=True, num_rows="fixed", key="stores_editor",
        disabled=["store_code"],
        column_config={
            "store_code": "Store code", "store_name": "Store name", "cluster": "Cluster", "area": "Area",
            "sft": st.column_config.NumberColumn("SFT (sq ft)", min_value=0),
            "opening_date": st.column_config.DateColumn("Opening date"),
            "rent": st.column_config.NumberColumn("Rent (₹/month)", min_value=0)})
    if st.button("Save store changes", type="primary"):
        changed = 0
        for (_, a), (_, b) in zip(df.iterrows(), edited.iterrows()):
            if not a.equals(b):
                od = b["opening_date"]
                db.update_store(
                    b["store_code"], store_name=b["store_name"], cluster=b["cluster"] or None, area=b["area"] or None,
                    sft=None if pd.isna(b["sft"]) else float(b["sft"]),
                    opening_date=None if pd.isna(od) else str(od),
                    rent=None if pd.isna(b["rent"]) else float(b["rent"]))
                changed += 1
        st.success(f"{changed} store(s) updated.")


def _logs_tab():
    logs = db.recent_logs(300)
    if not logs:
        return st.info("No logins recorded yet.")
    df = pd.DataFrame(logs)[["username", "status", "login_time", "logout_time"]]
    st.dataframe(df, width="stretch", hide_index=True)


def _sessions_tab():
    sess = db.list_sessions()
    if not sess:
        return st.info("No active sessions.")
    for s in sess:
        c1, c2, c3 = st.columns([3, 3, 1])
        c1.write(f"**{s['username']}** · {s['role']}")
        c2.caption(f"last seen {str(s.get('last_seen'))[:19]} · expires {str(s.get('expires'))[:16]}")
        if c3.button("Sign out", key=f"so_{s['token'][:8]}"):
            db.delete_session(s["token"])
            st.rerun()


def render():
    ph("ADMIN", "data & backups · users · stores · audit", "06")
    sel = cm.tab_bar(TABS, "adm_tab")
    {"DATA & BACKUPS": _data_tab, "USERS": _users_tab, "STORES": _stores_tab,
     "AUDIT LOGS": _logs_tab, "ACTIVE SESSIONS": _sessions_tab}[sel]()
