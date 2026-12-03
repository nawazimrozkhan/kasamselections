"""
Run:  python tests/test_auth.py
Checks that a login can NOT be carried in a URL, and that sessions are re-validated server-side.
"""
import sys, types, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

class QP(dict):
    def clear(self): super().clear()
st = types.ModuleType("streamlit"); st.session_state = {}; st.query_params = QP()
st.cache_resource = st.cache_data = lambda *a, **k: (a[0] if a and callable(a[0]) else (lambda f: f))
sys.modules["streamlit"] = st
bc = types.ModuleType("bcrypt"); bc.hashpw = lambda a, b: b"hash:" + a; bc.gensalt = lambda: b""
bc.checkpw = lambda a, b: b == b"hash:" + a; sys.modules["bcrypt"] = bc

from auth import database as db
USERS = {"upload1": {"username": "upload1", "password_hash": "hash:pw123456", "role": "SALE_UPDATE", "is_active": True, "page_access": []}}
SESS = {}
db.get_user = lambda u: USERS.get(u.strip().lower())
db.recent_failures = lambda u, minutes=10: 0
db.log_login = lambda u, s: None
db.log_logout = lambda u: None
db.create_session = lambda token, user, hours=12: SESS.__setitem__(token, {"token": token, "username": user["username"]})
db.get_session = lambda token: SESS.get(token)
db.touch_session = lambda token: None
db.delete_session = lambda token: SESS.pop(token, None)
from auth import auth_manager as am

ok = fail = 0
def check(c, label):
    global ok, fail
    if c: ok += 1; print(f"  ✔ {label}")
    else: fail += 1; print(f"  ✘ FAIL: {label}")

good, _ = am.attempt_login("upload1", "pw123456")
check(good and st.session_state["authed"], "login works")
check("s" not in st.query_params and not any("token" in str(v) for v in st.query_params.values()), "login token is NOT put in the URL")
token = st.session_state["token"]
check(am.restore_session() is True, "same tab stays logged in")

# someone opens a link that carries the old ?s=<token> in a brand-new tab (empty session)
leaked_tab_state = {}
st.session_state = leaked_tab_state; st.query_params = QP({"s": token})
check(am.restore_session() is False and "s" not in st.query_params, "a copied URL with ?s=<token> does NOT log anyone in, and the token is stripped from the bar")

# admin signs the user out -> the live tab is logged out at the next re-check
st.session_state = {}; st.query_params = QP()
am.attempt_login("upload1", "pw123456"); token = st.session_state["token"]
SESS.pop(token)                                                   # Admin -> Active Sessions -> Sign out
check(am.restore_session() is True, "within the re-check window nothing changes yet")
st.session_state["_checked_at"] = time.time() - 3600
check(am.restore_session() is False and not st.session_state.get("authed"), "after the re-check the signed-out session is dead")

# disabled user
st.session_state = {}; am.attempt_login("upload1", "pw123456"); USERS["upload1"]["is_active"] = False
st.session_state["_checked_at"] = 0
check(am.restore_session() is False, "a disabled user is logged out")
USERS["upload1"]["is_active"] = True

# role change is picked up
st.session_state = {}; am.attempt_login("upload1", "pw123456"); USERS["upload1"]["role"] = "MANAGEMENT"
st.session_state["_checked_at"] = 0
check(am.restore_session() is True and st.session_state["role"] == "MANAGEMENT", "role change takes effect at the re-check")

# wrong password
st.session_state = {}
check(am.attempt_login("upload1", "nope")[0] is False and not st.session_state.get("authed"), "wrong password rejected")
print(f"\n{ok} passed, {fail} failed"); sys.exit(1 if fail else 0)
