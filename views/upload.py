import io

import pandas as pd
import streamlit as st

import config
import data_access as da
import masterstore
from ingest import validate_and_load
from schema import REPORTS
from ui import ph, panel, html_table, esc, R
from views import common as cm


def _status_table():
    status = da.status()
    rows = []
    for r in REPORTS:
        s = status.get(r, {})
        rows.append({"REPORT": config.REPORT_TITLES[r], "ROWS": s.get("rows", 0),
                     "FROM": s.get("min_date", "—"), "TO": s.get("max_date", "—"),
                     "LAST": s.get("last_upload", "—"), "BY": s.get("uploaded_by", "—")})
    df = pd.DataFrame(rows)
    panel("Data currently loaded", html_table(df, [
        ("Report", "REPORT", "text"), ("Rows", "ROWS", "qty"), ("From", "FROM", "text"),
        ("To", "TO", "text"), ("Last upload", "LAST", "text"), ("By", "BY", "text")], max_height=False))


def _gaps(report: str):
    """Dates with no data between first and last date (a missed morning upload).
    Uses the already-cached frames, so nothing is re-downloaded."""
    df = {"DSR": da.sale_unscoped, "GRC": da.purchase, "DCO": da.dispatch}[report]()
    if df.empty:
        return []
    have = set(df["DATE"].dt.normalize().unique())
    full = pd.date_range(df["DATE"].min(), df["DATE"].max(), freq="D")
    return [d for d in full if d not in have]


def render():
    ph("UPLOAD", "daily morning upload — new data is ADDED to history, nothing existing is wiped", "05")
    _status_table()
    st.markdown("")

    report = st.radio("Which report?", list(REPORTS), format_func=lambda r: config.REPORT_TITLES[r],
                      horizontal=True, key="up_report")
    mode = REPORTS[report]["mode"]
    st.caption("Rows for the dates in your file are added (and replace only those same dates if you re-upload). "
               "Every other date stays exactly as it is." if mode == "append_by_date" else
               "This is a stock position: the new snapshot becomes current. The previous one is backed up first.")

    f = st.file_uploader(f"{report} Excel file (.xlsx)", type=["xlsx"], key=f"up_file_{report}")
    if f is None:
        return _gaps_box()

    key = (report, f.name, f.size)
    cache = st.session_state.get("up_cache")
    if not cache or cache["key"] != key:
        with st.spinner("Reading and checking the file… (large files take 1–2 minutes)"):
            df, err = validate_and_load(io.BytesIO(f.getvalue()), report)
            prepared = masterstore.prepare_upload(report, df) if err is None else None
        cache = {"key": key, "df": df, "err": err, "prepared": prepared}
        st.session_state["up_cache"] = cache

    if cache["err"]:
        st.error(f"❌ {cache['err']}")
        st.caption("Fix the file (or pick the right report type) and upload again. Nothing was saved.")
        return

    df, plan = cache["df"], cache["prepared"]["plan"]
    R(f'<div class="ok-box">✔ File is valid — {len(df):,} rows, all required columns found.</div>')
    st.markdown("")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("New rows in file", f"{plan['new_rows']:,}")
    c2.metric("Existing rows replaced", f"{plan['replaced_rows']:,}")
    if plan["min_date"] is not None:
        c3.metric("From", f"{pd.Timestamp(plan['min_date']):%d %b %Y}")
        c4.metric("To", f"{pd.Timestamp(plan['max_date']):%d %b %Y}")
    st.caption("Month file(s) touched: " + ", ".join(plan["parts"]) +
               " — a backup of each is taken before it is overwritten.")
    src = df.attrs.get("source_columns", {}).get("PARTY/SUPPLIER NAME")
    if src:
        sample = ", ".join(map(str, df["PARTY/SUPPLIER NAME"].dropna().astype(str).unique()[:4]))
        st.caption(f"Party is taken from the file's “{src}” column — e.g. {sample}")
    dropped = df.attrs.get("dropped_bad_dates", 0)
    if dropped:
        st.warning(f"{dropped:,} row(s) had an unreadable date and were skipped.")

    ok_to_save = True
    if plan.get("warn_shrink"):
        R('<div class="warn-box">⚠ This file has noticeably FEWER rows than what is already stored for the same dates '
          '(possibly a partial file — e.g. one store only). Saving will replace those dates with this smaller set.</div>')
        ok_to_save = st.checkbox("I understand — replace those dates anyway", key="up_shrink_ok")

    with st.expander("Preview first rows"):
        st.dataframe(df.head(10), width="stretch")

    if st.button("Confirm & save", type="primary", disabled=not ok_to_save, key="up_commit"):
        with st.spinner("Saving…"):
            res = masterstore.commit_upload(cache["prepared"], uploaded_by=st.session_state.get("username", ""))
            da.clear_caches()
            st.session_state.pop("up_cache", None)
        st.success(f"Saved. {report} now has {res['total_rows']:,} rows in total. Pages are updated.")
        st.balloons()
    _gaps_box()


def _gaps_box():
    with st.expander("Check for missed days (dates with no data)"):
        if st.button("Run check", key="up_gap_btn"):
            for r in ("DSR", "GRC", "DCO"):
                gaps = _gaps(r)
                if gaps:
                    shown = ", ".join(f"{d:%d %b}" for d in gaps[:30]) + (" …" if len(gaps) > 30 else "")
                    st.warning(f"{r}: {len(gaps)} date(s) without data — {shown}")
                else:
                    st.caption(f"{r}: no gaps ✔")
            st.caption("A day with genuinely no purchase / dispatch will also show here — normal for GRC / DCO.")
