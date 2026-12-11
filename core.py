"""
core.py — pure pandas logic (no Streamlit): exact store names across reports, period math
(Daily / WTD / MTD / YTD / festival / custom range), filters, rankings, breakdowns, and the
conversion of analysis tables into page-ready frames.
Every page is built from these, so Purchase / Dispatch / Sale / Stock behave the same.
"""
import re

import numpy as np
import pandas as pd

import config

PERIODS = ["DAILY", "WTD", "MTD", "YTD"]
CATEGORY_COLS = ["DIVISION", "SECTION", "DEPARTMENT"]
NON_STORE = {"UNSPECIFIED", "EXCESS"}

_ENTITY_RE = re.compile(config.ENTITY_PATTERN, re.I)
_WH_RE = re.compile(config.WAREHOUSE_REGEX, re.I)
_ENTITY_CODE_RE = re.compile(r"^(%s)[\s\-_/]+(.+)$" % "|".join(map(re.escape, config.DCO_ENTITY_CODES)))


# ── store names: EXACT names are shown; a loose key only matches spellings across reports ──
def store_key(name) -> str:
    """Spelling-insensitive identity: 'KASAM PULLAIAH BOMBAY CLOTH STORE.' == '...STORE/'.
    The legal entity stays in the key, so the three Hanamkonda stores remain three stores."""
    return re.sub(r"[^A-Z0-9]", "", str(name).upper())


def short_name(name) -> str:
    """'MAANGALYA SHOPPING MALL PVT LTD-KHAMMAM' -> 'KHAMMAM' (used only for matching / HO detection)."""
    s = re.sub(r"\s+", " ", str(name).strip().upper())
    m = _ENTITY_RE.match(s)
    if m:
        s = m.group(2).strip()
    s = s.strip(" ./-_")
    return config.STORE_ALIAS.get(s, s)


def is_warehouse(name) -> bool:
    """HO / warehouse / non-store buckets (exact or short name)."""
    return bool(_WH_RE.search(short_name(name)))

def firm_of(name) -> str:
    """Firm (legal entity) a store belongs to: 'MAANGALYA SHOPPING MALL PVT LTD-KHAMMAM' -> 'MAANGALYA'."""
    k = store_key(name)
    for label, prefix in config.FIRMS:
        if k.startswith(prefix):
            return label
    m = _ENTITY_RE.match(re.sub(r"\s+", " ", str(name).strip().upper()))
    return m.group(1).strip(" ./-_") if m else "OTHER"

def build_registry(*sources) -> dict:
    """Canonical exact spelling per store, first source wins (pass DSR, then SMR, then GRC):
    {"exact": {key: canonical name}, "tails": {short name: [canonical names]}}."""
    exact = {}
    for src in sources:
        if src is None:
            continue
        vc = pd.Series(list(src)).dropna().astype(str).str.strip().value_counts()
        for name in vc.index:                                   # most frequent spelling first
            if name:
                exact.setdefault(store_key(name), name)
    tails = {}
    for name in exact.values():
        if not is_warehouse(name):
            tails.setdefault(short_name(name), []).append(name)
    return {"exact": exact, "tails": tails}


def canon(name, reg) -> str:
    n = str(name).strip()
    return reg["exact"].get(store_key(n), n) if reg else n


def canon_col(series: pd.Series, reg) -> pd.Series:
    mp = {u: canon(u, reg) for u in series.dropna().unique()}
    return series.map(mp).astype("category")


# ── dispatch destination (typed by hand in DCO Remarks) ──────────────────────
def clean_remark(text) -> str:
    """Strip junk people type into Remarks: scan codes (AA7884228), symbols, trailing digits and the
    entity prefix (MSM-/KF-/ONE- …). Returns an upper-case candidate."""
    s = str(text).upper().replace("\n", " ").replace("\r", " ")
    s = re.sub(r"!.*$", "", s)
    s = re.sub(r"[^A-Z0-9 &/()._-]", "", s)
    s = re.sub(r"AA\d{4,}", " ", s)
    s = re.sub(r"\b[A-Z]\d{4}\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" ./-_")
    m = _ENTITY_CODE_RE.match(s)
    if m:
        s = m.group(2).strip(" ./-_")
    s = re.sub(r"(?<=[A-Z])\d+$", "", s).strip(" ./-_")
    s = re.sub(r"\s+[A-Z]$", "", s)
    return re.sub(r"\s+", " ", s)


def remark_entity_code(text):
    s = re.sub(r"[^A-Z0-9 &/()._-]", "", str(text).upper().replace("\n", " ")).strip(" ./-_")
    s = re.sub(r"AA\d{4,}", " ", s).strip()
    m = _ENTITY_CODE_RE.match(s)
    return m.group(1) if m else None


def resolve_remark(text, known=None) -> str:
    """Remark -> short store label (or UNSPECIFIED / EXCESS / EXHIBITION …), fuzzy-matched to `known`."""
    import difflib
    raw = re.sub(r"\s+", " ", str(text).upper().strip())
    cand = clean_remark(text)
    for key in (raw, cand):
        if key in config.DCO_ALIAS:
            return short_name(config.DCO_ALIAS[key])
    if cand in config.DCO_UNSPECIFIED_WORDS or re.match(r"^DC[-\s]?\d", cand) or cand.isdigit():
        return "UNSPECIFIED"
    if cand.startswith("EXCESS") or "ZERO STOCK" in cand:
        return "EXCESS"
    if cand.startswith("EXHIBITION"):
        return "EXHIBITION " + cand.replace("EXHIBITION", "").strip(" -(")
    cand = config.STORE_ALIAS.get(cand, cand)
    if known:
        if cand in known:
            return cand
        if len(cand) >= 4:
            hit = difflib.get_close_matches(cand, list(known), n=1, cutoff=config.DCO_FUZZY_CUTOFF)
            if hit:
                return hit[0]
    return cand


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def resolve_dco_store(site, remark, reg) -> str:
    """Exact store name for one DCO line: the store typed in Remarks, matched to the exact
    spelling used by DSR/SMR. When several legal entities have a store in the same town the
    entity code in the remark (MSM/KF/ONE) or the receiving HO in `Site Name` decides."""
    known = set(reg["tails"]) if reg else None
    short = resolve_remark(remark, known)
    if short in NON_STORE or short.startswith("EXHIBITION"):
        return short
    cands = (reg["tails"].get(short) if reg else None) or []
    if not cands:
        return short
    if len(cands) == 1:
        return cands[0]
    hint = config.DCO_ENTITY_HINT.get(remark_entity_code(remark) or "")
    if hint:
        f = [c for c in cands if store_key(c).startswith(hint)]
        if len(f) == 1:
            return f[0]
        cands = f or cands
    sk = store_key(site)
    return max(cands, key=lambda c: _common_prefix(store_key(c), sk))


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
                  include_ho=True, store_col="STORE", stores=None, parties=None) -> pd.DataFrame:
    out = df
    if out.empty:
        return out
    if division != "All" and "DIVISION" in out.columns:
        out = out[out["DIVISION"] == division]
    if section != "All" and "SECTION" in out.columns:
        out = out[out["SECTION"] == section]
    if department != "All" and "DEPARTMENT" in out.columns:
        out = out[out["DEPARTMENT"] == department]
    if stores and store_col in out.columns:
        out = out[out[store_col].isin(stores)]
    if parties and "PARTY" in out.columns:
        out = out[out["PARTY"].isin(parties)]
    if not include_ho and store_col in out.columns:
        wh = {s for s in out[store_col].dropna().unique() if is_warehouse(s) or str(s) in NON_STORE
              or str(s).startswith("EXHIBITION")}
        if wh:
            out = out[~out[store_col].isin(wh)]
    return out


def filter_options(df: pd.DataFrame, col: str):
    if df.empty or col not in df.columns:
        return ["All"]
    return ["All"] + sorted(str(x) for x in df[col].dropna().unique())


# ── aggregations ──────────────────────────────────────────────────────────────
def totals(df: pd.DataFrame) -> dict:
    if df is None or df.empty:
        return {"QTY": 0.0, "VALUE": 0.0, "LINES": 0}
    lines = int(df["LINES"].sum()) if "LINES" in df.columns else int(len(df))
    return {"QTY": float(df["QTY"].sum()), "VALUE": float(df["VALUE"].sum()), "LINES": lines}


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


def numbers_for_range(df: pd.DataFrame, start, end, lp_bounds=None, lp_label=None) -> dict:
    """Totals for [start, end] with last-year and (optionally) a 'previous period' comparison."""
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    cur = slice_dates(df, s, e)
    ly_s, ly_e = last_year_bounds(s, e)
    ly = slice_dates(df, ly_s, ly_e)
    lp = slice_dates(df, *lp_bounds) if lp_bounds else None
    t = totals(cur)
    days = n_days(s, e)
    return {
        "start": s, "end": e, "cur": cur, "days": days, "totals": t,
        "avg_day": t["VALUE"] / days if days else 0.0,
        "ly_totals": totals(ly), "ly_has_data": not ly.empty,
        "lp_totals": totals(lp) if lp is not None else None,
        "lp_has_data": (lp is not None and not lp.empty), "lp_label": lp_label,
    }


def overview_numbers(df: pd.DataFrame, anchor, kind: str) -> dict:
    s, e = period_bounds(anchor, kind)
    lp = last_period_bounds(s, e, kind)
    label = {"DAILY": "vs LW", "WTD": "vs LW", "MTD": "vs LM"}.get(kind)
    return numbers_for_range(df, s, e, lp, label)


def previous_equal_period(start, end):
    """The period of the same length immediately before [start, end]."""
    n = n_days(start, end)
    return pd.Timestamp(start) - pd.Timedelta(days=n), pd.Timestamp(start) - pd.Timedelta(days=1)


def month_bounds(year: int, month: int, cap=None):
    s = pd.Timestamp(year=year, month=month, day=1)
    e = s + pd.offsets.MonthEnd(0)
    if cap is not None and e > pd.Timestamp(cap):
        e = pd.Timestamp(cap)
    return s, e


def pivot_matrix(df: pd.DataFrame, rows: str, cols: str, metric="VALUE", max_cols=15, max_rows=200):
    """rows × cols table of `metric`, columns limited to the biggest ones."""
    if df.empty:
        return pd.DataFrame()
    g = df.groupby([rows, cols], observed=True)[metric].sum().reset_index()
    top_cols = g.groupby(cols, observed=True)[metric].sum().nlargest(max_cols).index
    g = g[g[cols].isin(top_cols)]
    pv = g.pivot_table(index=rows, columns=cols, values=metric, aggfunc="sum", fill_value=0, observed=True)
    pv = pv[pv.sum().sort_values(ascending=False).index]
    pv["TOTAL"] = pv.sum(axis=1)
    return pv.sort_values("TOTAL", ascending=False).head(max_rows)


WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def weekday_table(df: pd.DataFrame) -> pd.DataFrame:
    """Average value per calendar day for each weekday (a Saturday vs Tuesday pattern)."""
    if df.empty:
        return pd.DataFrame(columns=["WEEKDAY", "AVG_VALUE", "DAYS"])
    daily = df.groupby("DATE")["VALUE"].sum().reset_index()
    daily["WD"] = daily["DATE"].dt.weekday
    g = daily.groupby("WD")["VALUE"].agg(AVG_VALUE="mean", DAYS="count").reindex(range(7)).reset_index()
    g["WEEKDAY"] = [WEEKDAYS[i] for i in g["WD"]]
    return g[["WEEKDAY", "AVG_VALUE", "DAYS"]]


# ── party-name clean-up ───────────────────────────────────────────────────────
_PARTY_JUNK = re.compile(r"[.,]+")
_PARTY_WS = re.compile(r"\s+")


def party_key(name) -> str:
    """One spelling per party: UPPER, '.' and ',' -> space, extra spaces collapsed.
    'ABC PVT. LTD', 'ABC PVT.LTD' and 'abc  pvt ltd' all become 'ABC PVT LTD'."""
    if name is None or pd.isna(name):
        return "UNMAPPED"
    t = _PARTY_WS.sub(" ", _PARTY_JUNK.sub(" ", str(name).upper())).strip()
    return t or "UNMAPPED"


def clean_party(series: pd.Series) -> pd.Series:
    """party_key over a whole column (computed once per distinct value, so it stays fast)."""
    obj = series.astype(object)
    m = {v: party_key(v) for v in pd.unique(obj)}
    return obj.map(m)


# ── analysis tables -> page frames ────────────────────────────────────────────
def _cats(f: pd.DataFrame, cols) -> pd.DataFrame:
    f = f.copy()
    for c in cols:
        if c in f.columns:
            f[c] = f[c].astype("category")
    return f


def _nums(f: pd.DataFrame, cols) -> pd.DataFrame:
    f = f.copy()
    for c in cols:
        if c in f.columns:
            f[c] = f[c].astype("float32")
    if "LINES" in f.columns:
        f["LINES"] = f["LINES"].astype("int32")
    return f


_CAT = ["PARTY", "DIVISION", "SECTION", "DEPARTMENT"]
_NUM = ["QTY", "VALUE", "COST", "RSPVALUE", "MRPVALUE"]


def frame_sale(a: pd.DataFrame, reg) -> pd.DataFrame:
    if a.empty:
        return a
    f = a.copy()
    f["STORE"] = canon_col(f.pop("SITE"), reg)
    f["PARTY"] = clean_party(f["PARTY"])
    return _nums(_cats(f, _CAT), _NUM)


def frame_purchase(a: pd.DataFrame, reg) -> pd.DataFrame:
    if a.empty:
        return a
    f = a.copy()
    f["STORE"] = canon_col(f.pop("SITE"), reg)
    f["PARTY"] = clean_party(f["PARTY"])
    return _nums(_cats(f, _CAT + ["RECEIVE_NO"]), _NUM)


def resolve_dispatch_pairs(pairs: pd.DataFrame, reg) -> pd.Series:
    """pairs has SITE + REMARK (unique rows) -> exact store label per row."""
    return pd.Series([resolve_dco_store(s, r, reg) for s, r in zip(pairs["SITE"], pairs["REMARK"])],
                     index=pairs.index)


def dispatch_pair_map(a: pd.DataFrame, reg) -> pd.DataFrame:
    """(SITE, REMARK) -> exact destination store, computed ONCE from the whole dispatch analysis
    table so the overview pages and the Items tab always agree. Free-text / typo labels that match
    no known store and have very few lines are folded into UNSPECIFIED."""
    w = a.groupby(["SITE", "REMARK"], observed=True)["LINES"].sum().reset_index()
    w["STORE"] = resolve_dispatch_pairs(w, reg)
    known = set(reg["exact"].values()) if reg else set()
    tot = w.groupby("STORE")["LINES"].sum()
    weak = {x for x, c in tot.items()
            if x not in known and c < config.DCO_MIN_ROWS_NEW_STORE and x not in NON_STORE
            and not x.startswith("EXHIBITION")}
    if weak:
        w.loc[w["STORE"].isin(weak), "STORE"] = "UNSPECIFIED"
    return w[["SITE", "REMARK", "STORE"]]


def frame_dispatch(a: pd.DataFrame, reg) -> pd.DataFrame:
    if a.empty:
        return a
    f = a.merge(dispatch_pair_map(a, reg), on=["SITE", "REMARK"], how="left")
    f["ENTITY"] = canon_col(f["SITE"], reg)
    f["PARTY"] = clean_party(f["PARTY"])
    f = f.drop(columns=["SITE", "REMARK"])
    return _nums(_cats(f, _CAT + ["STORE", "STATUS"]), _NUM)


def frame_stock(a: pd.DataFrame, reg) -> pd.DataFrame:
    if a.empty:
        return a
    f = a.copy()
    f["STORE"] = canon_col(f.pop("SITE"), reg)
    f["PARTY"] = clean_party(f["PARTY"])
    return _nums(_cats(f, _CAT + ["AGE"]), _NUM + ["AGEQTY", "AGEDAYS"])


# ── barcode-level frames (Items tabs; built on demand for the months asked for) ──
def items_sale(raw: pd.DataFrame, reg) -> pd.DataFrame:
    if raw.empty:
        return raw
    f = pd.DataFrame({
        "DATE": raw["BILLDATE"].dt.normalize(), "STORE": canon_col(raw["SITENAME"].astype("string").str.strip(), reg),
        "PARTY": clean_party(raw["PARTY"]), "DIVISION": raw["DIVISION"], "SECTION": raw["SECTION"], "DEPARTMENT": raw["DEPARTMENT"],
        "BARCODE": raw["BARCODE"], "RSP": raw["RSP"], "QTY": raw["NETQTY"], "VALUE": raw["NETAMT"]})
    for c in ("STYLE CODE", "BRAND"):
        if c in raw.columns:
            f[c] = raw[c]
    return _cats(f, _CAT + ["BRAND", "STYLE CODE"])


def items_purchase(raw: pd.DataFrame, reg) -> pd.DataFrame:
    """Barcode-level goods inward (GRC). VALUE = RATE x QTY, same as the analysis table."""
    if raw.empty:
        return raw
    qty = pd.to_numeric(raw["QTY"], errors="coerce").fillna(0.0)
    rate = pd.to_numeric(raw["RATE"], errors="coerce").fillna(0.0)
    f = pd.DataFrame({
        "DATE": raw["GOOD INWARD DATE"].dt.normalize(),
        "STORE": canon_col(raw["OWNER SITE NAME"].astype("string").str.strip(), reg),
        "PARTY": clean_party(raw["PARTY"]), "DIVISION": raw["DIVISION"], "SECTION": raw["SECTION"],
        "DEPARTMENT": raw["DEPARTMENT"], "BARCODE": raw["BARCODE"], "QTY": qty, "VALUE": rate * qty})
    for c in ("STYLE CODE", "BRAND", "RECEIVE_NO"):
        if c in raw.columns:
            f[c] = raw[c]
    return _cats(f, _CAT + ["BRAND", "STYLE CODE"])


def items_dispatch(raw: pd.DataFrame, reg, pair_map: pd.DataFrame = None) -> pd.DataFrame:
    if raw.empty:
        return raw
    site = raw["STORE NAME"].astype("string").str.strip().astype(object)
    rem = (raw["REMARKS"] if "REMARKS" in raw.columns else pd.Series("", index=raw.index)).astype("string").fillna("").astype(object)
    pairs = pd.DataFrame({"SITE": site, "REMARK": rem}).drop_duplicates().reset_index(drop=True)
    if pair_map is not None and not pair_map.empty:
        pairs = pairs.merge(pair_map, on=["SITE", "REMARK"], how="left")
        miss = pairs["STORE"].isna()
        if miss.any():                                           # pair first seen after the tables were built
            pairs.loc[miss, "STORE"] = resolve_dispatch_pairs(pairs[miss], reg)
    else:
        pairs["STORE"] = resolve_dispatch_pairs(pairs, reg)
    key = pd.DataFrame({"SITE": site, "REMARK": rem}).merge(pairs, on=["SITE", "REMARK"], how="left")
    f = pd.DataFrame({
        "DATE": raw["DCO Date"].dt.normalize(), "STORE": key["STORE"].values, "BARCODE": raw["Barcode"],
        "PARTY": clean_party(raw["PARTY"]), "DIVISION": raw["DIVISION"], "SECTION": raw["SECTION"], "DEPARTMENT": raw["DEPARTMENT"],
        "QTY": raw["QTY"], "VALUE": raw["Rate"] * raw["QTY"]})
    if "DCO STATUS" in raw.columns:
        f["STATUS"] = raw["DCO STATUS"].values
    for c in ("STYLE CODE", "BRAND"):
        if c in raw.columns:
            f[c] = raw[c].values
    return _cats(f, _CAT + ["STORE", "STATUS", "BRAND", "STYLE CODE"])


def items_stock(raw: pd.DataFrame, reg) -> pd.DataFrame:
    if raw.empty:
        return raw
    f = pd.DataFrame({
        "STORE": canon_col(raw["SITE NAME"].astype("string").str.strip(), reg), "PARTY": clean_party(raw["PARTY"]),
        "DIVISION": raw["DIVISION"], "SECTION": raw["SECTION"], "DEPARTMENT": raw["DEPARTMENT"],
        "BARCODE": raw["BARCODE"], "MRP": raw["MRP"], "QTY": raw["CLOSING"],
        "VALUE": raw["COST PRICE"] * raw["CLOSING"]})
    for c in ("STYLE CODE", "BRAND", "SIZE"):
        if c in raw.columns:
            f[c] = raw[c]
    return _cats(f[f["QTY"] != 0], _CAT + ["BRAND", "STYLE CODE", "SIZE"])
