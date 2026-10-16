"""
core.py — pure pandas logic (no Streamlit): store-name cleanup, period math
(Daily / WTD / MTD / YTD / festival), filters, rankings, category breakdowns.
Every page is built from these, so Purchase / Dispatch / Sale behave the same.
"""
import re

import pandas as pd

import config

PERIODS = ["DAILY", "WTD", "MTD", "YTD"]
CATEGORY_COLS = ["DIVISION", "SECTION", "DEPARTMENT"]

_ENTITY_RE = re.compile(config.ENTITY_PATTERN, re.I)
_WH_RE = re.compile(config.WAREHOUSE_REGEX, re.I)


# ── store names ───────────────────────────────────────────────────────────────
def normalise_store(name) -> str:
    """'MAANGALYA SHOPPING MALL PVT LTD-KHAMMAM' -> 'KHAMMAM'; spelling aliases applied."""
    s = re.sub(r"\s+", " ", str(name).strip().upper())
    m = _ENTITY_RE.match(s)
    if m:
        s = m.group(2).strip()
    s = s.strip(" ./-_")
    return config.STORE_ALIAS.get(s, s)


_ENTITY_CODE_RE = re.compile(r"^(?:%s)[\s\-_/]+(.+)$" % "|".join(map(re.escape, config.DCO_ENTITY_CODES)))


def clean_remark(text) -> str:
    """Strip the junk people type into Remarks: scan codes (AA7884228), stray symbols,
    trailing digits, the entity prefix (MSM-/KF-/ONE- …). Returns an upper-case candidate."""
    s = str(text).upper().replace("\n", " ").replace("\r", " ")
    s = re.sub(r"!.*$", "", s)                                  # "NAGAR!NL!…" garbage tail
    s = re.sub(r"[^A-Z0-9 &/()._-]", "", s)                     # non-ascii / symbols
    s = re.sub(r"AA\d{4,}", " ", s)                            # glued scan codes
    s = re.sub(r"\b[A-Z]\d{4}\b", " ", s)                      # C0283
    s = re.sub(r"\s+", " ", s).strip(" ./-_")
    m = _ENTITY_CODE_RE.match(s)
    if m:
        s = m.group(1).strip(" ./-_")
    s = re.sub(r"(?<=[A-Z])\d+$", "", s).strip(" ./-_")         # "NAGAR71" -> "NAGAR" (keeps "KPSM01" alias path below)
    s = re.sub(r"\s+[A-Z]$", "", s)                              # stray trailing letter ("KODAD S")
    return re.sub(r"\s+", " ", s)


def resolve_remark(text, known=None, _fuzzy_cache=None) -> str:
    """Remark -> destination store name (or UNSPECIFIED / EXCESS / EXHIBITION …)."""
    import difflib
    raw = re.sub(r"\s+", " ", str(text).upper().strip())
    cand = clean_remark(text)
    for key in (raw, cand):                                      # alias on raw first ("KPSM01")
        if key in config.DCO_ALIAS:
            return config.DCO_ALIAS[key]
    if cand in config.DCO_UNSPECIFIED_WORDS or re.match(r"^DC[-\s]?\d", cand) or cand.isdigit():
        return "UNSPECIFIED"
    if cand.startswith(("EXCESS", "EXHIBITION")) or "ZERO STOCK" in cand:
        return "EXCESS" if cand.startswith("EXCESS") or "ZERO STOCK" in cand else "EXHIBITION " + cand.replace("EXHIBITION", "").strip(" -(")
    cand = config.STORE_ALIAS.get(cand, cand)
    if known:
        if cand in known:
            return cand
        if len(cand) >= 4:
            hit = difflib.get_close_matches(cand, list(known), n=1, cutoff=config.DCO_FUZZY_CUTOFF)
            if hit:
                return hit[0]
    return cand


def is_warehouse(short_name) -> bool:
    return bool(_WH_RE.search(str(short_name).strip().upper()))


def clean_store_col(series: pd.Series) -> pd.Series:
    uniq = series.dropna().unique()
    mapping = {u: normalise_store(u) for u in uniq}
    return series.map(mapping).astype("category")


# ── dates / periods ───────────────────────────────────────────────────────────
def fy_start(ts: pd.Timestamp) -> pd.Timestamp:
    year = ts.year if ts.month >= config.FY_START_MONTH else ts.year - 1
    return pd.Timestamp(year=year, month=config.FY_START_MONTH, day=1)


def period_bounds(anchor, kind: str):
    a = pd.Timestamp(anchor).normalize()
    if kind == "DAILY":
        return a, a
    if kind == "WTD":
        return a - pd.Timedelta(days=a.weekday()), a            # Monday → anchor
    if kind == "MTD":
        return a.replace(day=1), a
    if kind == "YTD":
        return fy_start(a), a
    raise ValueError(kind)


def last_year_bounds(start, end):
    return start - pd.DateOffset(years=1), end - pd.DateOffset(years=1)


def last_period_bounds(start, end, kind: str):
    """The comparable *previous* period: yesterday-week / last week / last month."""
    if kind == "DAILY":
        d = pd.Timedelta(days=7)                                   # same weekday last week
        return start - d, end - d
    if kind == "WTD":
        d = pd.Timedelta(weeks=1)
        return start - d, end - d
    if kind == "MTD":
        s = start - pd.DateOffset(months=1)
        e = min(s + (end - start), s + pd.offsets.MonthEnd(0))
        return s, e
    return None                                                    # YTD: only vs LY


def slice_dates(df: pd.DataFrame, start, end, col="DATE") -> pd.DataFrame:
    if df.empty:
        return df
    return df[(df[col] >= pd.Timestamp(start)) & (df[col] <= pd.Timestamp(end))]


def n_days(start, end) -> int:
    return int((pd.Timestamp(end) - pd.Timestamp(start)).days) + 1


def growth(new: float, old: float):
    """% change, or None when there is no base to compare against."""
    if not old:
        return None
    return (new - old) / abs(old) * 100.0


def festival_bounds(name: str, year: int):
    rng = config.FESTIVALS.get(name, {}).get(year)
    if not rng:
        return None
    return pd.Timestamp(rng[0]), pd.Timestamp(rng[1])


# ── filters ───────────────────────────────────────────────────────────────────
def apply_filters(df: pd.DataFrame, division="All", section="All", department="All",
                  include_ho=True, store_col="STORE", party="All", brand="All") -> pd.DataFrame:
    out = df
    if out.empty:
        return out
    if party != "All" and "PARTY" in out.columns:
        out = out[out["PARTY"] == party]
    if brand != "All" and "BRAND" in out.columns:
        out = out[out["BRAND"] == brand]
    if division != "All" and "DIVISION" in out.columns:
        out = out[out["DIVISION"] == division]
    if section != "All" and "SECTION" in out.columns:
        out = out[out["SECTION"] == section]
    if department != "All" and "DEPARTMENT" in out.columns:
        out = out[out["DEPARTMENT"] == department]
    if not include_ho and store_col in out.columns:
        wh = {s for s in out[store_col].dropna().unique() if is_warehouse(s)}
        if wh:
            out = out[~out[store_col].isin(wh)]
    return out


def filter_options(df: pd.DataFrame, col: str):
    if df.empty or col not in df.columns:
        return ["All"]
    return ["All"] + sorted(str(x) for x in df[col].dropna().unique())


# ── aggregations ──────────────────────────────────────────────────────────────
def totals(df: pd.DataFrame) -> dict:
    if df.empty:
        return {"QTY": 0.0, "VALUE": 0.0, "LINES": 0}
    return {"QTY": float(df["QTY"].sum()), "VALUE": float(df["VALUE"].sum()), "LINES": int(len(df))}


def group_totals(df: pd.DataFrame, by: str) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=[by, "QTY", "VALUE"])
    g = (df.groupby(by, observed=True)[["QTY", "VALUE"]].sum().reset_index()
           .sort_values("VALUE", ascending=False).reset_index(drop=True))
    return g


def top_bottom(df: pd.DataFrame, by: str, n: int):
    """(top n, bottom n) by VALUE. Bottom only counts entities that actually
    had activity (VALUE > 0) so a closed store doesn't dominate the list."""
    g = group_totals(df, by)
    g = g[g["VALUE"] > 0]
    top = g.head(n).reset_index(drop=True)
    bottom = g.sort_values("VALUE", ascending=True).head(n).reset_index(drop=True)
    return top, bottom


def with_share(g: pd.DataFrame) -> pd.DataFrame:
    g = g.copy()
    tot = g["VALUE"].sum()
    g["SHARE"] = (g["VALUE"] / tot * 100) if tot else 0.0
    return g


def trend(df: pd.DataFrame, kind: str) -> pd.DataFrame:
    """Series for the chart: per day, except YTD → per month."""
    if df.empty:
        return pd.DataFrame(columns=["PERIOD", "VALUE"])
    if kind == "YTD":
        key = df["DATE"].dt.to_period("M").dt.to_timestamp()
    else:
        key = df["DATE"].dt.normalize()
    out = df.groupby(key)["VALUE"].sum().reset_index()
    out.columns = ["PERIOD", "VALUE"]
    return out


def overview_numbers(df: pd.DataFrame, anchor, kind: str) -> dict:
    """Everything an overview KPI row needs: current, last-year and
    last-period totals plus per-day average."""
    s, e = period_bounds(anchor, kind)
    cur = slice_dates(df, s, e)
    ly_s, ly_e = last_year_bounds(s, e)
    ly = slice_dates(df, ly_s, ly_e)
    lp_b = last_period_bounds(s, e, kind)
    lp = slice_dates(df, *lp_b) if lp_b else None
    t = totals(cur)
    days = n_days(s, e)
    return {
        "start": s, "end": e, "cur": cur, "days": days,
        "totals": t, "avg_day": t["VALUE"] / days if days else 0.0,
        "ly_totals": totals(ly), "ly_has_data": not ly.empty,
        "lp_totals": totals(lp) if lp is not None else None,
        "lp_has_data": (lp is not None and not lp.empty),
        "lp_label": {"DAILY": "vs LW", "WTD": "vs LW", "MTD": "vs LM"}.get(kind),
    }


# ── dataset preparation (canonical → analysis columns) ───────────────────────
def prep_sale(dsr: pd.DataFrame) -> pd.DataFrame:
    if dsr.empty:
        return dsr
    out = pd.DataFrame({
        "DATE": dsr["BILLDATE"].dt.normalize(),
        "STORE": clean_store_col(dsr["SITENAME"]),
        "PARTY": dsr["PARTY/SUPPLIER NAME"].astype("string").str.strip().str.upper().astype("category"),
        "DIVISION": dsr["DIVISION"].astype("category"),
        "SECTION": dsr["SECTION"].astype("category"),
        "DEPARTMENT": dsr["DEPARTMENT"].astype("category"),
        "BARCODE": dsr["BARCODE"].astype("string"),
        "RSP": dsr["RSP"].astype("float32") if "RSP" in dsr.columns else 0.0,
        "QTY": dsr["NETQTY"].astype("float32"),
        "VALUE": dsr["NETAMT"].astype("float32"),
        "COST": (dsr["COST PRICE"] * dsr["NETQTY"]).astype("float32"),
    })
    for c in ("STYLE CODE", "BRAND"):
        if c in dsr.columns:
            out[c] = dsr[c].astype("category")
    return out


def prep_purchase(grc: pd.DataFrame) -> pd.DataFrame:
    if grc.empty:
        return grc
    out = pd.DataFrame({
        "DATE": grc["GOOD INWARD DATE"].dt.normalize(),
        "STORE": clean_store_col(grc["OWNER SITE NAME"]),
        "PARTY": grc["PARTY/SUPPLIER NAME"].astype("string").str.strip().str.upper().astype("category"),
        "DIVISION": grc["DIVISION"].astype("category"),
        "SECTION": grc["SECTION"].astype("category"),
        "DEPARTMENT": grc["DEPARTMENT"].astype("category"),
        "BARCODE": grc["BARCODE"].astype("string"),
        "RECEIVE_NO": grc["RECEIVE_NO"].astype("category"),
        "QTY": grc["QTY"].astype("float32"),
        "VALUE": (grc["RATE"] * grc["QTY"]).astype("float32"),
    })
    for c in ("STYLE CODE", "BRAND"):
        if c in grc.columns:
            out[c] = grc[c].astype("category")
    return out


def barcode_party_lookup(grc_prepared: pd.DataFrame) -> pd.Series:
    """BARCODE -> latest supplier (DCO and SMR carry no vendor, so we borrow it
    from the purchase history)."""
    if grc_prepared.empty:
        return pd.Series(dtype="object")
    last = (grc_prepared.sort_values("DATE")
            .drop_duplicates("BARCODE", keep="last").set_index("BARCODE")["PARTY"])
    return last.astype("object")


def _map_party(barcodes: pd.Series, lookup: pd.Series) -> pd.Series:
    """Party via the barcode's latest purchase; barcodes bought before the loaded
    purchase history (or never purchased through GRC) are labelled UNMAPPED."""
    return barcodes.map(lookup).astype(object).fillna("UNMAPPED").astype("category")


def prep_dispatch(dco: pd.DataFrame, party_lookup: pd.Series = None, known_stores=None) -> pd.DataFrame:
    if dco.empty:
        return dco
    entity = clean_store_col(dco["STORE NAME"])
    store = entity
    if config.DCO_STORE_FROM_REMARKS and "REMARKS" in dco.columns:
        rem = dco["REMARKS"].astype("string").str.strip()
        known = set(map(str, known_stores)) if known_stores is not None else None
        mp = {u: resolve_remark(u, known) for u in rem.dropna().unique()}
        real = rem.map(mp).astype(object).fillna("UNSPECIFIED")
        if known:
            vc = real.value_counts()
            weak = {x for x, c in vc.items()
                    if x not in known and c < config.DCO_MIN_ROWS_NEW_STORE and not is_warehouse(x)}
            if weak:
                real = real.where(~real.isin(weak), "UNSPECIFIED")
        store = real.astype("category")
    out = pd.DataFrame({
        "DATE": dco["DCO Date"].dt.normalize(),
        "STORE": store,
        "ENTITY": entity,
        "FROM": clean_store_col(dco["STOCK DISPATCH FROM"]),
        "DIVISION": dco["DIVISION"].astype("category"),
        "SECTION": dco["SECTION"].astype("category"),
        "DEPARTMENT": dco["DEPARTMENT"].astype("category"),
        "BARCODE": dco["Barcode"].astype("string"),
        "DOC NO": dco["DOC NO"].astype("category"),
        "QTY": dco["QTY"].astype("float32"),
        "VALUE": (dco["Rate"] * dco["QTY"]).astype("float32"),
        "RSP VALUE": (dco["RSP"] * dco["QTY"]).astype("float32"),
    })
    if "DCO STATUS" in dco.columns:
        out["STATUS"] = dco["DCO STATUS"].astype("category")
    for c in ("STYLE CODE", "BRAND"):
        if c in dco.columns:
            out[c] = dco[c].astype("category")
    if party_lookup is not None and not party_lookup.empty:
        out["PARTY"] = _map_party(out["BARCODE"], party_lookup)
    return out


def prep_stock(smr: pd.DataFrame, party_lookup: pd.Series = None) -> pd.DataFrame:
    if smr.empty:
        return smr
    out = pd.DataFrame({
        "STORE": clean_store_col(smr["SITE NAME"]),
        "DIVISION": smr["DIVISION"].astype("category"),
        "SECTION": smr["SECTION"].astype("category"),
        "DEPARTMENT": smr["DEPARTMENT"].astype("category"),
        "BARCODE": smr["BARCODE"].astype("string"),
        "QTY": smr["CLOSING"].astype("float32"),
        "VALUE": (smr["COST PRICE"] * smr["CLOSING"]).astype("float32"),      # at cost
        "MRP VALUE": (smr["MRP"] * smr["CLOSING"]).astype("float32"),
        "MRP": smr["MRP"].astype("float32"),
    })
    if "INWARD DATE" in smr.columns:
        out["INWARD DATE"] = pd.to_datetime(smr["INWARD DATE"], errors="coerce")
    for c in ("STYLE CODE", "BRAND"):
        if c in smr.columns:
            out[c] = smr[c].astype("category")
    if party_lookup is not None and not party_lookup.empty:
        out["PARTY"] = _map_party(out["BARCODE"], party_lookup)
    return out
