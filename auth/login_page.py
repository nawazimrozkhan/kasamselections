"""auth/login_page.py — the sign-in screen (logo + brand from config)."""
import streamlit as st

import config
from auth.auth_manager import attempt_login


def render():
    logo = config.BASE_DIR / config.LOGO_PATH
    _, mid, _ = st.columns([1, 1.1, 1])
    with mid:
        st.markdown('<div style="height:48px"></div>', unsafe_allow_html=True)
        if logo.exists():
            st.image(str(logo), width="stretch")
        else:
            st.markdown(f'<h2 style="text-align:center">{config.BRAND_NAME}</h2>', unsafe_allow_html=True)
        st.markdown(f'<div style="text-align:center;color:#7d8a92;font-size:11px;letter-spacing:.6px;'
                    f'text-transform:uppercase;margin-bottom:10px">{config.APP_SUBTITLE}</div>',
                    unsafe_allow_html=True)
        with st.form("login", clear_on_submit=False):
            u = st.text_input("Username")
            p = st.text_input("Password", type="password")
            go = st.form_submit_button("Sign in", width="stretch", type="primary")
        if go:
            ok, msg = attempt_login(u, p)
            if ok:
                st.rerun()
            else:
                st.error(msg)
