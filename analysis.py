"""
analysis.py - barcode-level master rows -> small per-month analysis tables.
Pure pandas (no Streamlit, no storage). masterstore.py writes the result to
analysis/<REPORT>/<month>.parquet; core.frame_* turns it into page frames.

Column contract (what core.frame_* and the pages expect):
  DSR: DATE SITE PARTY DIVISION SECTION DEPARTMENT QTY VALUE COST RSPVALUE LINES
  GRC: ... + RECEIVE_NO, VALUE = RATE*QTY, RSPVALUE, MRPVALUE
  DCO: ... + REMARK STATUS (SITE = receiving entity), VALUE = Rate*QTY, RSPVALUE
  SMR: SITE PARTY DIVISION SECTION DEPARTMENT AGE QTY VALUE(cost) MRPVALUE AGEQTY AGEDAYS LINES SNAPSHOT
       (AGEDAYS / AGEQTY = qty-weighted average days since last inward)
LINES = number of barcode-level rows folded into each analysis row.
"""
import pandas as pd

AGE_BINS = [-10_000, 30, 60, 90, 180, 365, 100_000]
AGE_LABELS = ["0\u201330", "31\u201360", "61\u201390", "91\u2013180", "181\u2013365", "365+"]
NO_DATE = "No date"
COMMON = ["DATE", "SITE", "PARTY", "DIVISION", "SECTION", "DEPARTMENT"]


def _txt(s, default="", upper=False, strip=True):
    out = s.astype("string")
    if strip:
        out = out.str.strip()
    if upper:
        out = out.str.upper()
    out = out.fillna(default)
    if default:
        out = out.mask(out == "", default)
    return out.astype("category")


def _num(raw, col):
    if col in raw.columns:
        return pd.to_numeric(raw[col], errors="coerce").fillna(0.0).astype("float64")
    return pd.Series(0.0, index=raw.index)


def _need(raw, report, cols):
    missing = [c for c in cols if c not in raw.columns]
    if missing:
        raise ValueError(f"{report} master is missing column(s) {', '.join(missing)} "
                         f"- re-upload / re-convert that report")


def _group(df, keys, sums):
    g = df.groupby(keys, observed=True, sort=True)
    out = g[sums].sum()
    out["LINES"] = g.size()
    out = out.reset_index()
    for k in keys:
        if isinstance(out[k].dtype, pd.CategoricalDtype):
            out[k] = out[k].astype(object)
    out["LINES"] = out["LINES"].astype("int64")
    return out


def _cats(raw):
    return {"PARTY": _txt(raw["PARTY"], "UNMAPPED", upper=True),
            "DIVISION": _txt(raw["DIVISION"], "UNKNOWN"),
            "SECTION": _txt(raw["SECTION"], "UNKNOWN"),
            "DEPARTMENT": _txt(raw["DEPARTMENT"], "UNKNOWN")}


def _sale(raw):
    _need(raw, "DSR", ["BILLDATE", "SITENAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "NETQTY", "NETAMT"])
    qty = _num(raw, "NETQTY")
    df = pd.DataFrame({"DATE": pd.to_datetime(raw["BILLDATE"]).dt.normalize(),
                       "SITE": _txt(raw["SITENAME"], "UNKNOWN"), **_cats(raw),
                       "QTY": qty, "VALUE": _num(raw, "NETAMT"),
                       "COST": _num(raw, "COST PRICE") * qty, "RSPVALUE": _num(raw, "RSP") * qty})
    return _group(df, COMMON, ["QTY", "VALUE", "COST", "RSPVALUE"])


def _purchase(raw):
    _need(raw, "GRC", ["GOOD INWARD DATE", "OWNER SITE NAME", "PARTY", "DIVISION", "SECTION",
                       "DEPARTMENT", "RECEIVE_NO", "QTY", "RATE"])
    qty = _num(raw, "QTY")
    df = pd.DataFrame({"DATE": pd.to_datetime(raw["GOOD INWARD DATE"]).dt.normalize(),
                       "SITE": _txt(raw["OWNER SITE NAME"], "UNKNOWN"), **_cats(raw),
                       "RECEIVE_NO": _txt(raw["RECEIVE_NO"], "UNKNOWN"),
                       "QTY": qty, "VALUE": _num(raw, "RATE") * qty,
                       "RSPVALUE": _num(raw, "RSP") * qty, "MRPVALUE": _num(raw, "MRP") * qty})
    return _group(df, COMMON + ["RECEIVE_NO"], ["QTY", "VALUE", "RSPVALUE", "MRPVALUE"])


def _dispatch(raw):
    _need(raw, "DCO", ["DCO Date", "STORE NAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "QTY", "Rate"])
    blank = pd.Series("", index=raw.index)
    qty = _num(raw, "QTY")
    df = pd.DataFrame({"DATE": pd.to_datetime(raw["DCO Date"]).dt.normalize(),
                       "SITE": _txt(raw["STORE NAME"], "UNKNOWN"), **_cats(raw),
                       # REMARK is NOT stripped: core.items_dispatch builds the same (SITE, REMARK) keys
                       "REMARK": _txt(raw["REMARKS"] if "REMARKS" in raw.columns else blank, "", strip=False),
                       "STATUS": _txt(raw["DCO STATUS"] if "DCO STATUS" in raw.columns else blank, ""),
                       "QTY": qty, "VALUE": _num(raw, "Rate") * qty, "RSPVALUE": _num(raw, "RSP") * qty})
    return _group(df, COMMON + ["REMARK", "STATUS"], ["QTY", "VALUE", "RSPVALUE"])


def _stock(raw):
    _need(raw, "SMR", ["SITE NAME", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "CLOSING", "COST PRICE", "MRP"])
    snap = (pd.to_datetime(raw["SNAPSHOT_DATE"], errors="coerce").max()
            if "SNAPSHOT_DATE" in raw.columns else pd.Timestamp.today().normalize())
    inward = (pd.to_datetime(raw["INWARD DATE"], errors="coerce") if "INWARD DATE" in raw.columns
              else pd.Series(pd.NaT, index=raw.index, dtype="datetime64[ns]"))
    age = (snap - inward).dt.days
    bucket = pd.cut(age, AGE_BINS, labels=AGE_LABELS).astype(object).fillna(NO_DATE)
    qty = _num(raw, "CLOSING")
    # exact age kept as sums so a page can show the average age in DAYS (= AGEDAYS / AGEQTY):
    # only rows that have a last-inward date and positive stock count
    w = qty.where(inward.notna() & (qty > 0), 0.0)
    df = pd.DataFrame({"SITE": _txt(raw["SITE NAME"], "UNKNOWN"), **_cats(raw), "AGE": _txt(bucket, NO_DATE),
                       "QTY": qty, "VALUE": _num(raw, "COST PRICE") * qty, "MRPVALUE": _num(raw, "MRP") * qty,
                       "AGEQTY": w, "AGEDAYS": age.fillna(0).clip(lower=0).astype("float64") * w})
    df = df[df["QTY"] != 0]                                  # same rows the Items tab keeps
    out = _group(df, ["SITE", "PARTY", "DIVISION", "SECTION", "DEPARTMENT", "AGE"],
                 ["QTY", "VALUE", "MRPVALUE", "AGEQTY", "AGEDAYS"])
    out["SNAPSHOT"] = snap
    return out


BUILDERS = {"DSR": _sale, "GRC": _purchase, "DCO": _dispatch, "SMR": _stock}


def build(report: str, raw: pd.DataFrame) -> pd.DataFrame:
    """Analysis table for ONE month file (or the SMR snapshot)."""
    if raw is None or raw.empty:
        return pd.DataFrame()
    return BUILDERS[report](raw)