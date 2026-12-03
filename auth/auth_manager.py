"""
auth/auth_manager.py — passwords (bcrypt), login, server-checked sessions.

SECURITY NOTE: the login is held only in this browser tab's Streamlit session — it is NOT put in the
URL, so copying / sharing the address bar link never shares a login. (An earlier version carried a
session token in the URL for refresh-persistence; that made the URL a password and was removed.
Any old "?s=..." in a URL is ignored and stripped.) A page refresh therefore asks for the password again.

Each login also gets a session row in Supabase. It is re-checked every minute, so:
  * Admin -> Active Sessions -> "Sign out" ends that person's session within a minute,
  * disabling / deleting a user logs them out within a minute,
  * a role or page-access change takes effect within a minute,
  * sessions expire after SESSION_HOURS.
"""
import secrets
import time

import bcrypt
import streamlit as st

from auth import database as db

MAX_FAILS = 5            # failed attempts allowed per 10 minutes
SESSION_HOURS = 12
MIN_PASSWORD_LEN = 8
RECHECK_SECONDS = 60     # how often a live session is re-validated against the database


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def _load_into_state(user: dict, token: str):
    st.session_state.update({
        "authed": True, "username": user["username"], "role": user["role"],
        "store_code": user.get("store_code"), "cluster": user.get("cluster"),
        "page_access": user.get("page_access") or [], "token": token, "_checked_at": time.time()})


def _clear_state():
    for k in list(st.session_state.keys()):
        del st.session_state[k]


def attempt_login(username: str, password: str):
    """Returns (ok, message)."""
    username = (username or "").strip().lower()
    if not username or not password:
        return False, "Enter username and password."
    if db.recent_failures(username) >= MAX_FAILS:
        return False, "Too many failed attempts. Try again in 10 minutes."
    user = db.get_user(username)
    if not user or not verify_password(password, user["password_hash"]):
        db.log_login(username, "FAILED")
        return False, "Wrong username or password."
    if not user.get("is_active", True):
        db.log_login(username, "DISABLED")
        return False, "This account is disabled. Contact the administrator."
    token = secrets.token_urlsafe(32)
    db.create_session(token, user, SESSION_HOURS)
    db.log_login(username, "SUCCESS")
    _load_into_state(user, token)                    # kept in server memory for this tab only — never in the URL
    return True, ""


def restore_session() -> bool:
    """Called on every run. True while this tab holds a valid login."""
    if "s" in st.query_params:                       # legacy / leaked token links: never honoured, removed from the bar
        st.query_params.clear()
    if not st.session_state.get("authed"):
        return False
    if time.time() - st.session_state.get("_checked_at", 0) < RECHECK_SECONDS:
        return True
    token = st.session_state.get("token")
    s = db.get_session(token) if token else None     # None if signed out by admin / expired
    user = db.get_user(s["username"]) if s else None
    if not s or not user or not user.get("is_active", True):
        if token:
            db.delete_session(token)
        _clear_state()
        return False
    _load_into_state(user, token)                    # pick up a changed role / page access
    db.touch_session(token)
    return True


def logout():
    token = st.session_state.get("token")
    user = st.session_state.get("username")
    try:
        if user:
            db.log_logout(user)
        if token:
            db.delete_session(token)
    finally:
        _clear_state()
        st.query_params.clear()
