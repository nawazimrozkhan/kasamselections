"""
auth/auth_manager.py — passwords (bcrypt), login, refresh-proof sessions.

A login creates a random session token stored in Supabase and put in the URL
(?s=...), so a browser refresh keeps you signed in until it expires (12 h) or
you sign out. Tokens are 256-bit random, so they can't be guessed.
"""
import secrets

import bcrypt
import streamlit as st

from auth import database as db

MAX_FAILS = 5            # failed attempts allowed per 10 minutes
SESSION_HOURS = 12
MIN_PASSWORD_LEN = 8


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
        "page_access": user.get("page_access") or [], "token": token})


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
    _load_into_state(user, token)
    st.query_params["s"] = token
    return True, ""


def restore_session() -> bool:
    """Called on every run: re-hydrate the login from ?s=<token> after a refresh."""
    if st.session_state.get("authed"):
        return True
    token = st.query_params.get("s")
    if not token:
        return False
    s = db.get_session(token)
    if not s:
        st.query_params.clear()
        return False
    user = db.get_user(s["username"])
    if not user or not user.get("is_active", True):
        db.delete_session(token)
        st.query_params.clear()
        return False
    _load_into_state(user, token)       # pick up latest role / page_access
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
        for k in list(st.session_state.keys()):
            del st.session_state[k]
        st.query_params.clear()
