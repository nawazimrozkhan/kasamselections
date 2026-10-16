"""
ingest.py — turns an uploaded Ginesys Excel into canonical rows and merges it
into the master history WITHOUT wiping anything that isn't being replaced.
No Streamlit imports here, so it is unit-testable and reusable by the local
convert_historical.py script.
"""
import io
import re
from datetime import datetime

import pandas as pd

from schema import REPORTS


def normalize(col) -> str:
    """Case / spacing / punctuation-insensitive header key ("Sub-Category" == "SUB CATEGORY")."""
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", str(col).upper()).split())


# ── parquet helpers (single place, so they can be swapped/patched) ───────────
def df_to_bytes(df: pd.DataFrame) -> bytes:
    buf = io.BytesIO()
    df.to_parquet(buf, index=False, compression="zstd")
    return buf.getvalue()


def bytes_to_df(data: bytes, columns=None) -> pd.DataFrame:
    if not data:
        return pd.DataFrame()
    if columns is None:
        return pd.read_parquet(io.BytesIO(data))
    try:
        return pd.read_parquet(io.BytesIO(data), columns=columns)
    except Exception:            # an optional column isn't in this file — take what exists
        df = pd.read_parquet(io.BytesIO(data))
        return df[[c for c in columns if c in df.columns]]


# ── reading ───────────────────────────────────────────────────────────────────
def _peek_report_date(file_like):
    """SMR files carry 'Report Date : 29-09-2026' in the title rows."""
    try:
        import openpyxl
        if hasattr(file_like, "seek"):
            file_like.seek(0)
        wb = openpyxl.load_workbook(file_like, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        for i, row in enumerate(ws.iter_rows(min_row=1, max_row=3, values_only=True)):
            for cell in row[:3]:
                m = re.search(r"(\d{2})-(\d{2})-(\d{4})", str(cell or ""))
                if m and "date" in str(cell).lower():
                    d, mo, y = map(int, m.groups())
                    return pd.Timestamp(year=y, month=mo, day=d)
    except Exception:
        pass
    finally:
        if hasattr(file_like, "seek"):
            file_like.seek(0)
    return None


def _clean_text(series: pd.Series) -> pd.Series:
    """Barcodes / doc numbers come as a mix of int and str in Excel — make them
    one consistent string type (NaN stays NaN)."""
    out = series.astype("string").str.strip()
    out = out.str.replace(r"\.0$", "", regex=True)
    return out


def validate_and_load(file_like, report_type: str):
    """Returns (df, error). df is canonical, typed, and ready to merge."""
    spec = REPORTS[report_type]
    try:
        df = pd.read_excel(file_like, header=spec["header_row"] - 1)
    except Exception as e:
        return None, f"Could not read the file — is it a valid .xlsx? ({e})"

    actual = {}
    for c in df.columns:                      # first occurrence wins
        actual.setdefault(normalize(c), c)

    found = {}
    for canon, accepted in spec["aliases"].items():
        for a in accepted:
            if normalize(a) in actual:
                found[canon] = actual[normalize(a)]
                break

    missing = [c for c in spec["required"] if c not in found]
    if missing:
        return None, ("Missing column(s): " + ", ".join(missing) +
                      f". Is this really a {report_type} export?")

    df = df[[found[c] for c in found]].copy()
    df.columns = list(found.keys())

    for c in spec["numeric_cols"]:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)
    for c in spec["text_cols"]:
        if c in df.columns:
            df[c] = _clean_text(df[c])

    dc = spec["date_col"]
    if dc:
        df[dc] = pd.to_datetime(df[dc], errors="coerce", dayfirst=True)
        bad = int(df[dc].isna().sum())
        df = df[df[dc].notna()].copy()
        if df.empty:
            return None, f"No valid dates found in '{dc}'."
        df.attrs["dropped_bad_dates"] = bad
    else:
        snap = _peek_report_date(file_like) or pd.Timestamp.today().normalize()
        df["SNAPSHOT_DATE"] = snap

    df["_uploaded_at"] = pd.Timestamp(datetime.now())
    df = df.reset_index(drop=True)
    df.attrs["source_columns"] = {canon: found[canon] for canon in found}   # canonical -> header in the file
    return df, None


# ── merging ───────────────────────────────────────────────────────────────────
def plan_merge(new_df: pd.DataFrame, old_df, report_type: str) -> dict:
    """Describe what a merge WILL do (no data changed) — shown before confirming."""
    spec = REPORTS[report_type]
    info = {"mode": spec["mode"], "new_rows": len(new_df),
            "old_rows": 0 if old_df is None else len(old_df),
            "replaced_rows": 0, "warn_shrink": False,
            "min_date": None, "max_date": None, "n_dates": 0}
    dc = spec["date_col"]
    if spec["mode"] == "snapshot":
        info["min_date"] = info["max_date"] = new_df["SNAPSHOT_DATE"].max()
        return info
    d = new_df[dc].dt.normalize()
    info["min_date"], info["max_date"], info["n_dates"] = d.min(), d.max(), d.nunique()
    if old_df is not None and not old_df.empty:
        overlap = old_df[old_df[dc].dt.normalize().isin(set(d.unique()))]
        info["replaced_rows"] = len(overlap)
        # a "partial" file (e.g. one store only) would silently shrink those dates
        if len(overlap) > 0 and len(new_df) < 0.9 * len(overlap):
            info["warn_shrink"] = True
    return info


def merge_with_master(new_df: pd.DataFrame, old_df, report_type: str) -> pd.DataFrame:
    """append_by_date: rows of the SAME dates are replaced (re-upload safe),
    every other date stays exactly as it was. snapshot: new snapshot becomes
    current (caller backs the old one up first)."""
    spec = REPORTS[report_type]
    if spec["mode"] == "snapshot" or old_df is None or old_df.empty:
        merged = new_df
    else:
        dc = spec["date_col"]
        new_dates = set(new_df[dc].dt.normalize().unique())
        keep = old_df[~old_df[dc].dt.normalize().isin(new_dates)]
        merged = pd.concat([keep, new_df], ignore_index=True)
    dc = spec["date_col"]
    if dc:
        merged = merged.sort_values(dc, kind="stable").reset_index(drop=True)
    return merged


def data_summary(df: pd.DataFrame, report_type: str) -> dict:
    spec = REPORTS[report_type]
    dc = spec["date_col"] or "SNAPSHOT_DATE"
    if df is None or df.empty or dc not in df.columns:
        return {"rows": 0, "min_date": None, "max_date": None}
    return {"rows": int(len(df)), "min_date": str(df[dc].min().date()),
            "max_date": str(df[dc].max().date())}
