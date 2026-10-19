"""
app.py — entry point. Login gate → numbered sidebar → page.
All brand text / paths come from config.py.
"""
import pandas as pd
import streamlit as st

import config

st.set_page_config(page_title=config.APP_TITLE, page_icon=config.PAGE_ICON,
                   layout="wide", initial_sidebar_state="expanded")

from ui import inject_css, R, esc
inject_css()

from auth import database as db


def _setup_needed():
    st.error("Supabase is not configured.")
    st.markdown("Add `SUPABASE_URL` and `SUPABASE_KEY` (the **service_role** key) to "
                "`.streamlit/secrets.toml` — see README.md, step 2.")
    st.stop()


if not db.configured():
    _setup_needed()

from auth import auth_manager, login_page
from auth.access_control import visible_pages

if not auth_manager.restore_session():
    login_page.render()
    st.stop()

import data_access as da
from views import purchase, dispatch, sale, stock, upload, admin, daily, periods
ROUTES = {"00": daily.render, "01": purchase.render, "02": dispatch.render, "03": sale.render,
          "04": stock.render, "05": upload.render, "06": admin.render}
SUBPAGES = [("03.1", "YTD", "YTD"), ("03.2", "MTD", "MTD"), ("03.3", "WTD", "WTD"),
            ("03.4", "MONTH ON MONTH", "MONTH"), ("03.5", "CUSTOM RANGE", "RANGE"),
            ("03.6", "FESTIVAL", "FESTIVAL")]
for _code, _lab, _kind in SUBPAGES:
    ROUTES[_code] = (lambda k=_kind: periods.render(k))
status = da.status()
latest = [pd.Timestamp(v["max_date"]) for v in status.values() if v.get("max_date")]
as_of = max(latest) if latest else None

R(f"""<div class="appbar">
<div><span class="crumb">{esc(config.BRAND_NAME)}</span><b>{esc(config.APP_SUBTITLE)}</b></div>
<div style="color:#7d8a92">{('DATA AS OF ' + as_of.strftime('%d-%b-%Y').upper()) if as_of is not None else 'NO DATA YET'}</div>
</div>""")

for _problem in da.problems():
    st.error(f"Could not open data — {_problem}. If the barcode-level files were loaded before the party column "
             "was added, re-run convert_historical.py (or re-upload the files).")

pages = visible_pages()
if any(c == "03" for c, _ in pages):          # same people who can see Sale get the period pages
    sub = [(c, f"{c} · {lab}") for c, lab, _ in SUBPAGES]
    at = next((i + 1 for i, (c, _) in enumerate(pages) if c == "00"), 0)
    pages = pages[:at] + sub + pages[at:]
with st.sidebar:
    R(f'<div style="padding:2px 0 12px"><div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">'
      f'<div style="width:24px;height:24px;background:#008060;border-radius:3px;display:flex;align-items:center;'
      f'justify-content:center;color:#fff;font-size:11px;font-weight:700">{esc(config.BRAND_BADGE)}</div>'
      f'<div style="font-weight:600;font-size:12.5px;color:#1a2024;text-transform:uppercase">{esc(config.APP_SUBTITLE)}</div></div>'
      + "".join(f'<div class="nav-note">{esc(r)}: {esc(status.get(r, {}).get("last_upload", "—"))}</div>'
                for r in ("DSR", "GRC", "DCO", "SMR"))
      + '</div><hr style="border:none;border-top:1px solid #d3d9dc;margin-bottom:10px">')
    st.info(f"**{st.session_state.get('username', '—')}**\n\n{st.session_state.get('role', '')}")
    labels = [lab for _, lab in pages]
    choice = st.radio("Navigation", labels, label_visibility="visible")
    if st.button("Sign out", width="stretch"):
        auth_manager.logout()
        st.rerun()

if not pages:
    st.error(f"No pages available for role '{st.session_state.get('role')}'. "
             "Sign out and log in again, or check this user's role in Admin → Users.")
    if st.button("Sign out"):
        auth_manager.logout()
        st.rerun()
    st.stop()
    
code = next(c for c, lab in pages if lab == choice)
ROUTES[code]()
