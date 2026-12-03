"""
auth/database.py — every Supabase call lives here (users, stores, login_logs,
sessions). Uses the service_role key, so it must only ever run server-side
(Streamlit does) and the key must stay in secrets, never in the repo.

Times are SAVED in UTC and converted to IST only in the rows returned for display
(recent_logs, list_sessions).
"""
from datetime import datetime, timedelta, timezone

import streamlit as st

import config

IST = timezone(timedelta(hours=5, minutes=30))


def _now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat() if dt else None


def _to_ist(value):
    if not value:
        return value
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:                      # no timezone stored -> it is UTC
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST).strftime("%d-%m-%Y %I:%M %p")


def _rows_ist(rows, *cols):
    for row in rows:
        for c in cols:
            if c in row:
                row[c] = _to_ist(row[c])
    return rows


def configured() -> bool:
    return bool(config.get_secret("SUPABASE_URL") and config.get_secret("SUPABASE_KEY"))


@st.cache_resource(show_spinner=False)
def _client():
    from supabase import create_client
    return create_client(config.get_secret("SUPABASE_URL"), config.get_secret("SUPABASE_KEY"))


def _t(name):
    return _client().table(name)


# ── users ─────────────────────────────────────────────────────────────────────
def get_user(username: str):
    r = _t("users").select("*").eq("username", username.strip().lower()).limit(1).execute()
    return r.data[0] if r.data else None


def list_users():
    return _t("users").select("*").order("username").execute().data or []


def create_user(username, password_hash, role, store_code=None, cluster=None, email=None, page_access=None):
    row = {"username": username.strip().lower(), "password_hash": password_hash, "role": role,
           "store_code": (store_code or None), "cluster": (cluster or None), "email": (email or None),
           "is_active": True, "page_access": page_access or []}
    _t("users").insert(row).execute()


def update_user(username: str, **fields):
    if fields:
        _t("users").update(fields).eq("username", username.strip().lower()).execute()


def rename_user(old: str, new: str):
    """Change a username everywhere (users, live sessions, login history). Returns an error string or None."""
    old, new = old.strip().lower(), new.strip().lower()
    if not new:
        return "New username is required."
    if new == old:
        return "That is already the username."
    if get_user(new):
        return "That username already exists."
    _t("users").update({"username": new}).eq("username", old).execute()
    _t("sessions").update({"username": new}).eq("username", old).execute()
    _t("login_logs").update({"username": new}).eq("username", old).execute()
    return None


def delete_user(username: str):
    _t("users").delete().eq("username", username.strip().lower()).execute()
    _t("sessions").delete().eq("username", username.strip().lower()).execute()


# ── stores ────────────────────────────────────────────────────────────────────
def list_stores():
    return _t("stores").select("*").order("store_code").execute().data or []


@st.cache_data(ttl=300, show_spinner=False)
def stores_in_cluster(cluster: str):
    r = _t("stores").select("store_code").eq("cluster", cluster).execute()
    return [x["store_code"] for x in (r.data or [])]


def add_stores(rows):
    """Insert only stores that don't exist yet (never overwrites admin edits)."""
    have = {s["store_code"] for s in list_stores()}
    new = [r for r in rows if r["store_code"] not in have]
    if new:
        _t("stores").insert(new).execute()
    return len(new)


def update_store(store_code: str, **fields):
    if fields:
        _t("stores").update(fields).eq("store_code", store_code).execute()
        stores_in_cluster.clear()


def delete_store(store_code: str):
    _t("stores").delete().eq("store_code", store_code).execute()
    stores_in_cluster.clear()


# ── login logs ────────────────────────────────────────────────────────────────
def log_login(username: str, status: str):
    _t("login_logs").insert({"username": username.strip().lower(), "status": status,
                             "login_time": _iso(_now())}).execute()


def log_logout(username: str):
    r = (_t("login_logs").select("id").eq("username", username.strip().lower())
         .eq("status", "SUCCESS").is_("logout_time", "null").order("id", desc=True).limit(1).execute())
    if r.data:
        _t("login_logs").update({"logout_time": _iso(_now())}).eq("id", r.data[0]["id"]).execute()


def recent_failures(username: str, minutes: int = 10) -> int:
    since = _iso(_now() - timedelta(minutes=minutes))
    r = (_t("login_logs").select("id").eq("username", username.strip().lower())
         .eq("status", "FAILED").gte("login_time", since).execute())
    return len(r.data or [])


def recent_logs(limit: int = 300):
    rows = _t("login_logs").select("*").order("id", desc=True).limit(limit).execute().data or []
    return _rows_ist(rows, "login_time", "logout_time")


# ── sessions ──────────────────────────────────────────────────────────────────
def create_session(token, user: dict, hours: int = 12):
    now = _now()
    _t("sessions").insert({
        "token": token, "username": user["username"], "role": user["role"],
        "store_code": user.get("store_code"), "cluster": user.get("cluster"),
        "expires": _iso(now + timedelta(hours=hours)),
        "login_time": _iso(now), "last_seen": _iso(now)}).execute()


def get_session(token: str):
    r = _t("sessions").select("*").eq("token", token).limit(1).execute()
    if not r.data:
        return None
    s = r.data[0]
    if datetime.fromisoformat(s["expires"].replace("Z", "+00:00")) < _now():
        delete_session(token)
        return None
    return s


def touch_session(token: str):
    _t("sessions").update({"last_seen": _iso(_now())}).eq("token", token).execute()


def delete_session(token: str):
    _t("sessions").delete().eq("token", token).execute()


def list_sessions():
    _t("sessions").delete().lt("expires", _iso(_now())).execute()      # drop expired
    rows = _t("sessions").select("*").order("last_seen", desc=True).execute().data or []
    return _rows_ist(rows, "login_time", "last_seen", "expires")
