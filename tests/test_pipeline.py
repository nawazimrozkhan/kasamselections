"""
Run:  python tests/test_pipeline.py
Builds synthetic Excel files in the REAL Ginesys layouts (title rows, header typos, mixed-type
barcodes, party in SUB CATEGORY, three Hanamkonda stores of different entities, hand-typed DCO
remarks) and pushes them through ingest -> monthly masters -> analysis tables -> every page tab,
using a Streamlit stub. (Parquet is swapped for pickle only if pyarrow isn't installed.)
"""
import os, pickle, shutil, sys, tempfile, types, time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["KS_FORCE_LOCAL"] = "1"
TMP = Path(tempfile.mkdtemp(prefix="ks_test_"))


# ───────────────────────── Streamlit stub ─────────────────────────
class _Ctx:
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def __getattr__(self, n): return _widget(n)
    def __iter__(self): return iter([_Ctx(), _Ctx()])


class StreamlitStub(types.ModuleType):
    def __init__(self):
        super().__init__("streamlit")
        self.session_state = {"role": "ADMIN", "username": "test", "page_access": []}
        self.query_params = {}
        self.secrets = {}
        self.sidebar = _Ctx()
        self.column_config = types.SimpleNamespace(NumberColumn=lambda *a, **k: None, DateColumn=lambda *a, **k: None)

    def _cache(self, *a, **k):
        def wrap(f):
            f.clear = lambda: None
            return f
        return wrap(a[0]) if a and callable(a[0]) else wrap
    cache_resource = cache_data = _cache

    def segmented_control(self, label, options, default=None, key=None, **k):
        return self.session_state.get(key, default)

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _widget(name)


def _widget(name):
    def f(*a, **k):
        key = k.get("key")
        S = st_stub.session_state
        if name in ("selectbox", "radio"):
            o = list(a[1]) if len(a) > 1 else list(k.get("options", []))
            if key in S and S[key] in o:
                return S[key]
            idx = k.get("index", 0) or 0
            return o[min(idx, len(o) - 1)] if o else None
        if name == "multiselect":
            return list(S.get(key, k.get("default", [])))
        if name == "checkbox":
            return S.get(key, k.get("value", False))
        if name == "number_input":
            return k.get("value", 0)
        if name == "date_input":
            return S.get(key, k.get("value"))
        if name == "text_input":
            return S.get(key, k.get("value", ""))
        if name == "tabs":
            return [_Ctx() for _ in a[0]]
        if name == "columns":
            n = a[0] if isinstance(a[0], int) else len(a[0])
            return [_Ctx() for _ in range(n)]
        if name in ("expander", "spinner", "form", "container", "empty", "progress"):
            return _Ctx()
        if name == "data_editor":
            return a[0]
        if name in ("file_uploader", "button", "form_submit_button", "download_button"):
            return None if name == "file_uploader" else False
        if name == "stop":
            raise SystemExit
        return None
    return f


st_stub = StreamlitStub()
sys.modules["streamlit"] = st_stub
bc = types.ModuleType("bcrypt"); bc.hashpw = lambda a, b: b"x"; bc.gensalt = lambda: b"s"; bc.checkpw = lambda a, b: True
sys.modules["bcrypt"] = bc

import config
config.LOCAL_DATA_DIR = TMP / "ks_data"

try:
    import pyarrow  # noqa
except ImportError:
    import ingest, masterstore
    def _to(df): return pickle.dumps(df)
    def _from(b, columns=None):
        if not b: return pd.DataFrame()
        df = pickle.loads(b)
        return df if columns is None else df[[c for c in columns if c in df.columns]]
    ingest.df_to_bytes = masterstore.df_to_bytes = _to
    ingest.bytes_to_df = masterstore.bytes_to_df = _from
    print("(pyarrow not installed here — using pickle in place of parquet for this test only)")

import core, ingest, masterstore, storage, analysis
from ingest import validate_and_load

ok = fail = 0
def check(cond, label):
    global ok, fail
    if cond: ok += 1; print(f"  ✔ {label}")
    else: fail += 1; print(f"  ✘ FAIL: {label}")

# ───────────────────────── synthetic data ─────────────────────────
rng = np.random.default_rng(7)
M, K, ONE = "MAANGALYA SHOPPING MALL PVT LTD", "KASAM FASHIONS PVT.LTD", "ONE SHOPPING MALL"
DSR_STORES = [f"{M}-KHAMMAM", f"{M}-HANAMKONDA", f"{K}-HANMAKONDA", f"{ONE}-HANAMKONDA", f"{K}-PILERU",
              f"{K}- JAMMIKUNTA", "KASAM PULLAIAH WEDDING MALL.", "VARNAM."]
SMR_STORES = [f"{M}-KHAMMAM", f"{M}-HANAMKONDA", f"{K}-HANMAKONDA", f"{ONE}-HANAMKONDA", f"{K}-PILERU",
              f"{K}- JAMMIKUNTA", "KASAM PULLAIAH WEDDING MALL/", "VARNAM/", "KASAM SELECTIONS - HO", f"{M} - HO"]
PARTIES_RAW = ["M.G.CREATIONS", "OM CREATIONS", "BUCHA EXPORTS PVT LTD(PA PUSHPA)", "GAMMA TEX", "DELTA WEAR", "ZETA KIDS"]
PARTIES = [" ".join(p.replace(".", " ").split()) for p in PARTIES_RAW]   # same clean-up as core.party_key
SECTIONS = {"BOYS": ["SHIRTS", "JEANS"], "GIRLS": ["FROCKS", "TOPS"], "INFANTS": ["ROMPERS"]}
BARCODES = [f"89012345{i:05d}" for i in range(120)]
BC_PARTY = {b: PARTIES_RAW[i % len(PARTIES_RAW)] for i, b in enumerate(BARCODES)}
BC_CAT = {b: (list(SECTIONS)[i % 3], SECTIONS[list(SECTIONS)[i % 3]][i % len(SECTIONS[list(SECTIONS)[i % 3]])]) for i, b in enumerate(BARCODES)}
# (receiving HO in DCO Site Name, remark typed by hand, expected exact store)
DCO_CASES = [
    (f"{M}-HO-HYD", "MSM-KHAMMAM", f"{M}-KHAMMAM"),
    (f"{M}-HO-HYD", "MSM-HANAMKONDA", f"{M}-HANAMKONDA"),
    (f"{K} - FM-HYD", "KF-HNK", f"{K}-HANMAKONDA"),
    (f"{ONE}-HO-HYD", "ONE-HANAMKONDA", f"{ONE}-HANAMKONDA"),
    (f"{K} - FM-HYD", "KF-PILERU", f"{K}-PILERU"),
    (f"{K} - FM-HYD", "AA7884228\nKF-JAMMIKUNTA", f"{K}- JAMMIKUNTA"),
    (f"{M}-HO-HYD", "VARNAM", "VARNAM."),
    (f"{K} - FM-HYD", "KPWEDDINGMALL", "KASAM PULLAIAH WEDDING MALL."),
    (f"{M}-HO-HYD", "MSM-BODUPPAL", "BODUPPAL"),
    (f"{M}-HO-HYD", "MSM-KHAMMAM S", f"{M}-KHAMMAM"),
]

def days(a, b):
    d = a
    while d <= b:
        yield d; d += timedelta(days=1)

def make_dsr(a, b, rows_per_day=60):
    out = []
    for d in days(a, b):
        for k in range(rows_per_day):
            bc_ = BARCODES[rng.integers(len(BARCODES))]; q = int(rng.integers(1, 4)); rsp = float(rng.integers(3, 15) * 100)
            out.append({"SITENAME": DSR_STORES[rng.integers(len(DSR_STORES))], "SITE SHORT NAME": "X",
                        "BILLDATE": pd.Timestamp(d), "BILLNO": f"B{d:%m%d}{k:03d}", "DIVISION": "KIDS WEAR",
                        "SECTION": BC_CAT[bc_][0], "DEPARTMENT": BC_CAT[bc_][1],
                        "VENDOR": "KASAM SELECTIONS - HO-HYD : MSM-SUM27981",           # internal entity, NOT the party
                        "BARCODE": int(bc_) if k % 2 else bc_, "STYLE CODE": f"ST{bc_[-3:]}", "BRAND": "KB",
                        "SUB CATEGORY": BC_PARTY[bc_],
                        "COST": rsp * 0.5, "RSP": rsp, "BILL QUANTITY": q, "NET AMOUNT": rsp * q * 0.95})
    return pd.DataFrame(out)

def make_grc(a, b):
    out = []
    for d in days(a, b):
        for k in range(8):
            bc_ = BARCODES[rng.integers(len(BARCODES))]
            out.append({"OWNER SITE NAME": "KSS-HO-HYD", "SUPPLIER_ID": 1, "GOOD INWARD DATE": pd.Timestamp(d),
                        "RECEIVE_NO": f"R{d:%m%d}{k:02d}", "SUPPLIER_NAME": BC_PARTY[bc_] + "-DELHI", "DIVISION": "KIDS WEAR",
                        "SECTION": BC_CAT[bc_][0], "DEPARTEMENT": BC_CAT[bc_][1], "BARCODE": bc_,
                        "STYLE CODE": f"ST{bc_[-3:]}", "BRAND": "KB", "SUB CATEGORY": BC_PARTY[bc_],
                        "RATE": 300.0, "RSP": 700.0, "MRP": 800.0, "RECEIVED_QUANTITY": int(rng.integers(20, 120))})
    return pd.DataFrame(out)

def make_dco(a, b):
    out = []
    weights = np.array([8, 8, 6, 4, 6, 4, 4, 4, 3, 3], dtype=float); weights /= weights.sum()
    for d in days(a, b):
        for k in range(60):
            bc_ = BARCODES[rng.integers(len(BARCODES))]
            site, remark, _ = DCO_CASES[rng.choice(len(DCO_CASES), p=weights)]
            if k == 0: remark = "stock transfer"          # rare free-text noise
            out.append({"DCO Date": pd.Timestamp(d), "FROM": "KASAM SELECTIONS - HO-HYD", "Doc No": f"DC{d:%m%d}{k % 6}",
                        "Site Name": site, "Barcode": bc_, "Division": "KIDS WEAR",
                        "Section": BC_CAT[bc_][0], "Department": BC_CAT[bc_][1], "Style code": f"ST{bc_[-3:]}", "Brand": "KB",
                        "sub category": BC_PARTY[bc_], "Rate": 300.0, "MRP": 800.0, "RSP": 700.0, "Qty": int(rng.integers(2, 20)),
                        "DCO Status": "Received" if k % 25 else "Pending", "Remarks": remark})
    return pd.DataFrame(out)

def make_smr():
    out = []
    for s in SMR_STORES:
        for bc_ in BARCODES[:80]:
            out.append({"SITE NAME": s, "SHORT CODE": "X", "BARCODE": bc_, "DIVISION": "KIDS WEAR",
                        "SECTION": BC_CAT[bc_][0], "DEPARTMENT": BC_CAT[bc_][1], "BRAND": "KB", "STYLE": f"ST{bc_[-3:]}",
                        "SUBCATEGORY": BC_PARTY[bc_], "COST": 300.0, "RSP": 700.0, "MRP": 800.0,
                        "LAST INWARD DATE": pd.Timestamp("2026-09-01") - pd.Timedelta(days=int(rng.integers(0, 400))),
                        "CLOSINGSTOCKQTY": int(rng.integers(0, 15)), "UNSETTLESALEQTY": 0, "EFFECTIVE STOCK": int(rng.integers(0, 15))})
    return pd.DataFrame(out)

def to_xlsx(df, name, title_rows=0, report_date="29-09-2026"):
    p = TMP / name
    with pd.ExcelWriter(p, engine="openpyxl") as w:
        df.to_excel(w, index=False, startrow=title_rows)
        if title_rows:
            ws = w.sheets["Sheet1"]; ws["A1"] = "Realtime Report"; ws["A2"] = f"Report Date : {report_date}"
    return p

# ───────────────────────── 1. names ─────────────────────────
print("\n[1] exact store names")
check(core.store_key("KASAM PULLAIAH WEDDING MALL.") == core.store_key("KASAM PULLAIAH WEDDING MALL/"), "trailing . vs / is the same store")
check(core.store_key("KASAM FASHIONS PVT.LTD-PILERU") == core.store_key("KASAM FASHIONS PVT LTD-PILERU"), "PVT.LTD vs PVT LTD is the same store")
hk = {core.store_key(x) for x in (f"{M}-HANAMKONDA", f"{K}-HANMAKONDA", f"{ONE}-HANAMKONDA")}
check(len(hk) == 3, "three Hanamkonda stores of different entities stay three stores")
reg = core.build_registry(pd.Series(DSR_STORES), pd.Series(SMR_STORES))
check(core.canon("VARNAM/", reg) == "VARNAM." and core.canon("KASAM PULLAIAH WEDDING MALL/", reg) == "KASAM PULLAIAH WEDDING MALL.",
      "SMR spelling resolves to the DSR (exact) spelling")
check(core.canon(f"{M}-HANAMKONDA", reg) == f"{M}-HANAMKONDA", "exact name kept as-is")
check(core.is_warehouse("KASAM SELECTIONS - HO") and core.is_warehouse(f"{M} - HO") and not core.is_warehouse(f"{M}-KHAMMAM"), "HO sites detected on exact names")
for site, remark, want in DCO_CASES:
    got = core.resolve_dco_store(site, remark, reg)
    check(got == want, f"DCO {remark!r} → {want!r}" + ("" if got == want else f" (got {got!r})"))
check(core.resolve_dco_store(f"{M}-HO-HYD", "", reg) == "UNSPECIFIED" and core.resolve_dco_store("x", "EXCESS", reg) == "EXCESS", "blank → UNSPECIFIED, EXCESS kept")
_k = {"KODAD", "GADWAL", "HUBBALLI", "BELAGAVI", "DILSUKHNAGAR", "A S RAO NAGAR", "MAHABUBABAD", "THORRUR"}
for raw, want in [("MSM-BELGAVI", "BELAGAVI"), ("AA7884228\nMSM-DILSUKHNAGAR", "DILSUKHNAGAR"), ("GADWALAA7881886", "GADWAL"),
                  ("MSM-K0DAD", "KODAD"), ("KF-GADWEL", "GADWAL"), ("THORRUR C0283", "THORRUR"), ("MSM-HUBBALI", "HUBBALLI"),
                  ("DC-26-27-00107298", "UNSPECIFIED"), ("EXHIBITION-UPPAL", "EXHIBITION UPPAL")]:
    check(core.resolve_remark(raw, _k) == want, f"remark {raw!r} → {want!r}")

# ───────────────────────── 2. ingest ─────────────────────────
print("\n[2] ingest: real layouts, party = SUB CATEGORY")
dsr_aug = to_xlsx(make_dsr(date(2026, 8, 1), date(2026, 8, 31)), "dsr_aug.xlsx")
dsr_sep = to_xlsx(make_dsr(date(2026, 9, 1), date(2026, 9, 28)), "dsr_sep.xlsx")
grc_x = to_xlsx(make_grc(date(2026, 8, 1), date(2026, 9, 28)), "grc.xlsx")
dco_x = to_xlsx(make_dco(date(2026, 8, 1), date(2026, 9, 28)), "dco.xlsx", title_rows=2)
smr_x = to_xlsx(make_smr(), "smr.xlsx", title_rows=2)
loaded = {}
for rep, p in [("DSR", dsr_aug), ("GRC", grc_x), ("DCO", dco_x), ("SMR", smr_x)]:
    df, err = validate_and_load(str(p), rep)
    check(err is None and len(df) > 0, f"{rep} validates ({0 if df is None else len(df):,} rows) err={err}")
    loaded[rep] = df
    if df is not None:
        check("PARTY" in df.columns and df["PARTY"].isin(PARTIES_RAW).all(), f"{rep} party comes from SUB CATEGORY (not VENDOR / supplier)")
check(loaded["DSR"]["PARTY"].str.contains("HO-HYD").sum() == 0, "DSR VENDOR (internal entity) is NOT used as party")
check(not loaded["DSR"]["BARCODE"].str.contains(r"\.0$").any(), "mixed int/str barcodes unified")
check(loaded["SMR"]["SNAPSHOT_DATE"].iloc[0] == pd.Timestamp("2026-09-29"), "SMR report date read from title row")
_, err = validate_and_load(str(to_xlsx(pd.DataFrame({"foo": [1]}), "bad.xlsx")), "DSR")
check(err and "Missing column" in err, "wrong file rejected with a clear message")

# ───────────────────────── 3. masterstore + analysis tables ─────────────────────────
print("\n[3] monthly masters, add-never-wipe, backups, analysis tables")
prep = masterstore.prepare_upload("DSR", loaded["DSR"]); masterstore.commit_upload(prep, "test")
df_sep, _ = validate_and_load(str(dsr_sep), "DSR")
masterstore.commit_upload(masterstore.prepare_upload("DSR", df_sep), "test")
n_aug = len(masterstore.read_part("DSR", "2026-08")); n_sep = len(masterstore.read_part("DSR", "2026-09"))
check(masterstore.list_parts("DSR") == ["2026-08", "2026-09"] and masterstore.list_analysis_parts("DSR") == ["2026-08", "2026-09"],
      "master + analysis month files exist")
check(n_aug == len(loaded["DSR"]) and n_sep == len(df_sep), "Aug history untouched after Sep upload")
raw_aug_val = loaded["DSR"]["NETAMT"].sum()
a_aug = masterstore.bytes_to_df(storage.read("analysis/DSR/2026-08.parquet"))
check(abs(a_aug["VALUE"].sum() - raw_aug_val) < 1 and a_aug["LINES"].sum() == n_aug, "analysis total & line count == barcode-level total")
check(len(a_aug) < n_aug, f"analysis table is smaller ({len(a_aug):,} vs {n_aug:,} rows)")
p2 = masterstore.prepare_upload("DSR", df_sep)
check(p2["plan"]["replaced_rows"] == n_sep and not p2["plan"]["warn_shrink"], "re-upload = replace, no warning")
masterstore.commit_upload(p2, "test")
check(len(masterstore.read_part("DSR", "2026-09")) == n_sep, "re-upload does NOT duplicate rows")
check(len(masterstore.list_backups("DSR")) >= 1, "backup taken before overwrite")
check(masterstore.prepare_upload("DSR", df_sep[df_sep["SITENAME"] == DSR_STORES[0]])["plan"]["warn_shrink"], "partial file triggers shrink warning")
for _ in range(6):
    masterstore.commit_upload(masterstore.prepare_upload("DSR", df_sep), "test"); time.sleep(1.05)
check(len([b for b in masterstore.list_backups("DSR") if b.startswith("2026-09_")]) <= config.KEEP_BACKUPS, "backups pruned")
for rep in ("GRC", "DCO", "SMR"):
    masterstore.commit_upload(masterstore.prepare_upload(rep, loaded[rep]), "test")
check(all(masterstore.read_status().get(r, {}).get("rows", 0) > 0 for r in ("DSR", "GRC", "DCO", "SMR")), "status manifest has all 4 reports")
check(len(masterstore.list_parts("SMR")) == 1, "SMR keeps a single current snapshot")
# analysis tables are rebuildable from barcode-level history
shutil.rmtree(config.LOCAL_DATA_DIR / "analysis")
check(masterstore.analysis_stale("DSR"), "missing analysis tables detected")
for r in ("DSR", "GRC", "DCO", "SMR"): masterstore.rebuild_analysis(r)
check(not masterstore.analysis_stale("DSR") and not masterstore.analysis_stale("SMR"), "rebuild restores analysis tables")

# ───────────────────────── 4. page frames ─────────────────────────
print("\n[4] page frames (exact stores, party, dispatch destinations)")
import data_access as da
sale, purchase, dispatch, stock = da.sale(), da.purchase(), da.dispatch(), da.stock()
check(set(sale["STORE"].astype(str)) == set(DSR_STORES), "sale stores are the EXACT DSR names (3 Hanamkonda stores separate)")
check({"VARNAM.", "KASAM PULLAIAH WEDDING MALL."} <= set(stock["STORE"].astype(str)) and "VARNAM/" not in set(stock["STORE"].astype(str)),
      "stock uses the DSR spelling for the same store")
exp = {w for _, _, w in DCO_CASES}
got = set(dispatch["STORE"].astype(str))
check(exp - {"BODUPPAL"} <= got and "UNSPECIFIED" in got and "BODUPPAL" in got, "dispatch destinations = exact store names (+UNSPECIFIED, + unknown store with enough rows)")
check(f"{K}-HANMAKONDA" in got and f"{ONE}-HANAMKONDA" in got and f"{M}-HANAMKONDA" in got, "all three Hanamkonda stores receive dispatch separately")
check(set(sale["PARTY"].astype(str)) <= set(purchase["PARTY"].astype(str)) | set(PARTIES), "party matches across sale / purchase")
check(set(sale["PARTY"].astype(str)) <= set(PARTIES) and set(stock["PARTY"].astype(str)) <= set(PARTIES), "party = SUB CATEGORY everywhere, no UNMAPPED")
raw = masterstore.load_report("DSR")
check(abs(sale["VALUE"].sum() - raw["NETAMT"].sum()) < 5, "sale total reconciles with barcode-level data")
check(abs(purchase["VALUE"].sum() - (loaded["GRC"]["RATE"] * loaded["GRC"]["QTY"]).sum()) < 5, "purchase value = rate × qty")
check(abs(dispatch["QTY"].sum() - loaded["DCO"]["QTY"].sum()) < 1, "dispatch qty reconciles")
check(core.apply_filters(stock, include_ho=False)["STORE"].astype(str).map(core.is_warehouse).sum() == 0, "HO sites hidden when unticked")
check(core.apply_filters(dispatch, include_ho=False)["STORE"].astype(str).isin(core.NON_STORE).sum() == 0, "UNSPECIFIED hidden when unticked")
check(len(core.apply_filters(sale, stores=[DSR_STORES[0]])) > 0 and set(core.apply_filters(sale, stores=[DSR_STORES[0]])["STORE"].astype(str)) == {DSR_STORES[0]}, "store multiselect filter")
one_party = PARTIES[0]
check(set(core.apply_filters(sale, parties=[one_party])["PARTY"].astype(str)) == {one_party}, "party multiselect filter")

# ───────────────────────── 5. periods, date chooser, month, range ─────────────────────────
print("\n[5] period maths")
a = pd.Timestamp("2026-09-23")
check(core.period_bounds(a, "WTD") == (pd.Timestamp("2026-09-21"), a), "WTD starts Monday")
check(core.period_bounds(a, "YTD")[0] == pd.Timestamp("2026-04-01") and core.period_bounds(pd.Timestamp("2026-02-10"), "YTD")[0] == pd.Timestamp("2025-04-01"), "YTD = financial year")
check(core.growth(120, 100) == 20.0 and core.growth(5, 0) is None, "growth / N/A")
raw_d = raw[raw["BILLDATE"].dt.normalize() == pd.Timestamp("2026-09-10")]
ov = core.overview_numbers(sale, pd.Timestamp("2026-09-10"), "DAILY")
check(abs(ov["totals"]["VALUE"] - raw_d["NETAMT"].sum()) < 1 and ov["totals"]["LINES"] == len(raw_d), "DAILY for a CHOSEN date == barcode-level total for that date")
check(ov["lp_has_data"] and ov["lp_label"] == "vs LW", "daily compares with same weekday last week")
rg = core.numbers_for_range(sale, "2026-09-05", "2026-09-14", core.previous_equal_period("2026-09-05", "2026-09-14"), "vs prev period")
rr = raw[(raw["BILLDATE"] >= "2026-09-05") & (raw["BILLDATE"] <= "2026-09-14 23:59")]
check(abs(rg["totals"]["VALUE"] - rr["NETAMT"].sum()) < 1 and rg["days"] == 10 and rg["lp_has_data"], "custom range total & previous equal period")
check(core.previous_equal_period("2026-09-05", "2026-09-14") == (pd.Timestamp("2026-08-26"), pd.Timestamp("2026-09-04")), "previous equal period bounds")
check(core.month_bounds(2026, 8) == (pd.Timestamp("2026-08-01"), pd.Timestamp("2026-08-31")), "month bounds")
mtd = core.slice_dates(sale, *core.period_bounds(sale["DATE"].max(), "MTD"))
top, bottom = core.top_bottom(mtd, "STORE", 3)
check(len(top) == 3 and len(bottom) == 3 and top["VALUE"].iloc[0] >= bottom["VALUE"].iloc[0], "top 3 / bottom 3 stores")
check(abs(core.group_totals(mtd, "DEPARTMENT")["VALUE"].sum() - mtd["VALUE"].sum()) < 1, "category breakdown sums to total")
pv = core.pivot_matrix(mtd, "STORE", "SECTION", "VALUE")
check(abs(pv["TOTAL"].sum() - mtd["VALUE"].sum()) < 1 and pv.shape[0] == len(DSR_STORES), "store × section matrix reconciles")
wt = core.weekday_table(mtd)
check(len(wt) == 7 and wt["DAYS"].sum() == mtd["DATE"].nunique(), "weekday table")
check(core.festival_bounds("RAKHI", 2026) == (pd.Timestamp("2026-08-22"), pd.Timestamp("2026-08-28")), "festival lookup")

# ───────────────────────── 6. barcode-level items on demand ─────────────────────────
print("\n[6] barcode-level items (on demand)")
it = da.items("DSR", "2026-09-05", "2026-09-14")
check(abs(it["VALUE"].sum() - rr["NETAMT"].sum()) < 1 and set(it["STORE"].astype(str)) <= set(DSR_STORES), "items(DSR) for a range == barcode-level, exact store names")
check(it["BARCODE"].astype(str).nunique() > 20, "items carry barcodes")
itd = da.items("DCO", "2026-09-01", "2026-09-28")
check(set(itd["STORE"].astype(str)) <= set(dispatch["STORE"].astype(str)) | {"UNSPECIFIED"}, "items(DCO) resolve to the same store names")
its = da.items("SMR")
check(abs(its["QTY"].sum() - stock["QTY"].sum()) < 1, "items(SMR) total == analysis stock total")

# ───────────────────────── 7. every page / tab ─────────────────────────
print("\n[7] pages render")
from views import purchase as v_pur, dispatch as v_dis, sale as v_sal, stock as v_stk, upload as v_up, admin as v_adm
import ui
from auth import database as authdb
authdb.list_users = lambda: [{"username": "nawaz", "role": "ADMIN", "store_code": None, "cluster": None, "email": None, "is_active": True, "page_access": []}]
authdb.list_stores = lambda: [{"store_code": "X", "store_name": "X", "cluster": "A", "area": None, "sft": 1200, "opening_date": "2024-01-01", "rent": 50000}]
authdb.recent_logs = lambda n=300: [{"username": "nawaz", "status": "SUCCESS", "login_time": "t", "logout_time": None}]
authdb.list_sessions = lambda: []
authdb.get_user = lambda u: None
S = st_stub.session_state
S["username"] = "nawaz"
for k in ("dis_it_go", "sal_it_go", "stk_it_go"): S[k] = True            # tick "load barcode-level data"
PAGES = [("Purchase", v_pur, "pur_tab"), ("Dispatch", v_dis, "dis_tab"), ("Sale", v_sal, "sal_tab"),
         ("Stock", v_stk, "stk_tab"), ("Admin", v_adm, "adm_tab")]
for name, mod, key in PAGES:
    for tab in mod.TABS:
        S[key] = tab
        try:
            mod.render(); check(True, f"{name} · {tab}")
        except Exception as e:
            import traceback; traceback.print_exc(); check(False, f"{name} · {tab} ({type(e).__name__}: {e})")
    S.pop(key, None)
# daily with a chosen date + 'previous day' comparison
S["sal_tab"] = "DAILY"; S["sal_daily_day_2026-09-28"] = date(2026, 9, 10); S["sal_daily_cmp"] = "Previous day"
try: v_sal.render(); check(True, "Sale · DAILY with chosen date + previous-day comparison")
except Exception as e: check(False, f"daily chooser ({e})")
for k in ("sal_tab", "sal_daily_day_2026-09-28", "sal_daily_cmp"): S.pop(k, None)
# filters through the sidebar widgets
S.update({"sal_stores": [DSR_STORES[1]], "sal_parties": [PARTIES[0]], "sal_tab": "MTD"})
try: v_sal.render(); check(True, "Sale with store + party multiselect filters")
except Exception as e: check(False, f"filters ({e})")
for k in ("sal_stores", "sal_parties", "sal_tab"): S.pop(k, None)
try: v_up.render(); check(True, "Upload page renders")
except Exception as e: check(False, f"Upload ({e})")
check(isinstance(v_up._gaps("DSR"), list), "missed-day check runs")
html = ui.html_table(pd.DataFrame({"S": ["A"], "VALUE": [1234567.0], "QTY": [10.0], "SHARE": [50.0], "R": [12.5]}),
                     [("S", "S", "text"), ("V", "VALUE", "money"), ("Q", "QTY", "qty"), ("Sh", "SHARE", "share"), ("R", "R", "pct")])
check("₹12,34,567" in html and "50.0%" in html and "12.5%" in html, "Indian number format + % rendering")
check("rgba(0,128,96" in ui.heat_table(pv), "heat-map matrix renders")

# ───────────────────────── 8. roles ─────────────────────────
print("\n[8] role-based scoping")
S.update({"role": "STORE_MANAGER", "store_code": f"{M}-KHAMMAM"})
check(set(da.sale()["STORE"].astype(str)) == {f"{M}-KHAMMAM"}, "store manager sees only their (exact) store")
authdb.stores_in_cluster = lambda c: [f"{K}-PILERU", "VARNAM."]
S.update({"role": "CLUSTER_MANAGER", "cluster": "A"})
check(set(da.sale()["STORE"].astype(str)) == {f"{K}-PILERU", "VARNAM."}, "cluster manager sees only their cluster")
S["role"] = "MANAGEMENT"
check(len(da.sale()) == len(da.sale_unscoped()), "management sees everything")
from auth.access_control import visible_pages
check([c for c, _ in visible_pages()] == ["01", "02", "03", "04", "05"], "MANAGEMENT: all pages except Admin")
S["role"] = "ADMIN"
check([c for c, _ in visible_pages()] == ["01", "02", "03", "04", "05", "06"], "ADMIN: all pages")
S["role"] = "SALE_UPDATE"; check([c for c, _ in visible_pages()] == ["05"], "SALE_UPDATE: upload only")
S["role"] = "ADMIN"

# ───────────────────────── 9. empty state ─────────────────────────
print("\n[9] empty data")
config.LOCAL_DATA_DIR = TMP / "empty"
da.clear_caches()
try:
    for mod in (v_pur, v_dis, v_sal, v_stk): mod.render()
    check(True, "all pages handle 'no data yet'")
except Exception as e:
    import traceback; traceback.print_exc(); check(False, f"empty state ({e})")

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)
