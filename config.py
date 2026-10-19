"""
config.py - the ONLY place brand / paths / secrets / naming rules live.
Nothing brand-specific is hard-coded anywhere else in the app.
To clone this app for another brand: edit this file (+ replace assets/logo.png).
"""
import os
from pathlib import Path

# -- Brand ---------------------------------------------------------------------
BRAND_NAME      = "KASAM SELECTIONS"          # shown in app bar, login, admin
BRAND_LEGAL     = "Kasam Selections"
APP_TITLE       = "KSSI"                      # browser tab title
APP_SUBTITLE    = "SALES INTELLIGENCE"
BRAND_BADGE     = "KS"                        # small square badge in sidebar
PAGE_ICON       = "◆"
LOGO_PATH       = "assets/logo.png"           # login screen logo (replace file)
DEFAULT_SECRET_SESSION = "ks-default-session-secret-change-me"

# -- Paths ---------------------------------------------------------------------
BASE_DIR        = Path(__file__).parent
LOCAL_DATA_DIR  = BASE_DIR / "ks_data"        # used only when GitHub storage isn't configured
MASTER_DIR      = "master"                    # <storage>/master/DSR/2026-09.parquet ...
ANALYSIS_DIR    = "analysis"                  # <storage>/analysis/DSR/2026-09.parquet (small aggregates)
BACKUP_DIR      = "backups"                   # <storage>/backups/DSR/<part>_<timestamp>.parquet
KEEP_BACKUPS    = 5                           # newest N backups kept per report
STATUS_FILE     = "master/_status.json"       # last-upload info per report

# -- Secrets (st.secrets first, then environment variables) ---------------------
def get_secret(name: str, default: str = "") -> str:
    try:
        import streamlit as st
        v = st.secrets.get(name)
        if v:
            return str(v)
    except Exception:
        pass
    return os.environ.get(name, default)

# Keys the app expects (documented in .streamlit/secrets.toml.example):
#   SUPABASE_URL, SUPABASE_KEY (service_role), SESSION_SECRET,
#   GITHUB_TOKEN, GITHUB_REPO ("owner/repo"), GITHUB_BRANCH (optional)

# -- Reports -------------------------------------------------------------------
REPORT_TITLES = {
    "DSR": "DSR — Store Sale (barcode level)",
    "GRC": "GRC — Purchase (goods inward)",
    "DCO": "DCO — Warehouse → Store dispatch",
    "SMR": "SMR — Stock on hand",
}

# -- Store-name rules ----------------------------------------------------------
# Selections sells inside several group legal entities, so Ginesys names look
# like "MAANGALYA SHOPPING MALL PVT LTD-KHAMMAM" / "KASAM FASHIONS PVT.LTD-PILERU".
# Group 2 of this pattern is the short store name. Add new entity words here.
ENTITY_PATTERN = (r"^(.*?(?:PVT\.?\s*LTD\.?|PRIVATE LIMITED|SHOPPING MALL|FASHIONS|SELECTIONS|BROTHERS))"
                  r"\s*[-_–]\s*(.+)$")

# Known spelling mismatches between reports (applied after prefix-stripping).
STORE_ALIAS = {
    "HANMAKONDA":  "HANAMKONDA",
    "MAHBUBABAD":  "MAHABUBABAD",
    "SULLURUPETA": "SULLURPETA",
}

# DCO "Site Name" is only the receiving entity's head office (e.g. ...-HO-HYD); the real
# destination store is typed by hand in Remarks ("MSM-BELAGAVI", "KF-PILERU", "KPWEDDINGMALL" ...).
# core.resolve_remark() cleans it: strips these entity prefixes, junk scan-codes, applies the
# aliases below, then fuzzy-matches against the store names seen in the DSR.
DCO_STORE_FROM_REMARKS = True
DCO_ENTITY_CODES = ["MSM", "ONE", "OSM", "KF", "KKF", "VKF", "KSH"]
DCO_ALIAS = {            # short codes people type -> store name as it appears in the DSR
    "HNK": "HANAMKONDA", "GDWL": "GADWAL", "GADWEL": "GADWAL", "NLG": "NALGONDA", "SDPT": "SIDDIPET",
    "IBPT": "IBRAHIMPATNAM", "RTC": "R T C X ROAD", "R T C-X ROAD": "R T C X ROAD",
    "KPWEDDINGMALL": "KASAM PULLAIAH WEDDING MALL", "KPBOMBAY": "KASAM PULLAIAH BOMBAY CLOTH STORE",
    "KPB": "KASAM PULLAIAH BOMBAY CLOTH STORE", "KPSM01": "KASAM PULLAIAH SHOPPING MALL",
    "KPSM": "KASAM PULLAIAH SHOPPING MALL", "KASAMBROTHER": "KASAMBROTHERS",
    "JANATA": "KASAM PULLAIAH JANATHA SALE", "JANATA-FM": "KASAM PULLAIAH JANATHA SALE",
    "JANATA-FMJANATA-FM": "KASAM PULLAIAH JANATHA SALE", "SENATE": "SENATE FASHIONS",
}
# Remark entity code -> start of the store_key (letters/digits only) of that legal entity.
# Decides between same-town stores of different entities (e.g. the three Hanamkonda stores).
# KKF / VKF / KSH: add them here once you know which entity they stand for.
DCO_ENTITY_HINT = {"MSM": "MAANGALYA", "KF": "KASAMFASHIONS", "ONE": "ONESHOPPING", "OSM": "ONESHOPPING"}
# Firm (group legal entity) of a store: (label shown in the app, start of the store_key).
# First match wins. Names matching nothing fall back to the text before "-" , else "OTHER".
FIRMS = [
    ("MAANGALYA",         "MAANGALYA"),
    ("KASAM FASHIONS",    "KASAMFASHIONS"),
    ("KASAM PULLAIAH",    "KASAMPULLAIAH"),
    ("KASAM BROTHERS",    "KASAMBROTHER"),
    ("ONE SHOPPING MALL", "ONESHOPPING"),
    ("KASAM SELECTIONS",  "KASAMSELECTIONS"),
]
DCO_UNSPECIFIED_WORDS = {"", "FM", "HO", "HO-HYD", "NA", "NIL", "DM", "CTL"}   # -> UNSPECIFIED
DCO_FUZZY_CUTOFF = 0.80
# A label that matches no known store (DSR / stock sites) is only trusted as a NEW store once it has
# at least this many dispatch rows; otherwise it is typo / free-text noise -> UNSPECIFIED.
DCO_MIN_ROWS_NEW_STORE = 100

# A site is a warehouse / head-office if its (short) name matches this.
# (also treats the non-store buckets that dispatch remarks can resolve to)
WAREHOUSE_REGEX = r"(^|[\s_\-])HO(-HYD)?$|^UNSPECIFIED$|^EXCESS|^EXHIBITION"

# -- Periods -------------------------------------------------------------------
FY_START_MONTH  = 4          # financial year starts 1 April (YTD = FY-to-date)
DEFAULT_TOP_N   = 3

# -- Roles ---------------------------------------------------------------------
ROLES = ["ADMIN", "MANAGEMENT", "CLUSTER_MANAGER", "STORE_MANAGER", "SALE_UPDATE"]

# -- Festival calendar (from/to per year). Add next year's dates each year. ----
FESTIVALS = {
    "SANKRANTHI": {2023: ("2023-01-01","2023-01-14"), 2024: ("2024-01-01","2024-01-14"),
                   2025: ("2025-01-01","2025-01-14"), 2026: ("2026-01-01","2026-01-14")},
    "UGADI":      {2023: ("2023-03-16","2023-03-22"), 2024: ("2024-04-03","2024-04-09"),
                   2025: ("2025-03-24","2025-03-30"), 2026: ("2026-03-13","2026-03-19")},
    "RAMZAN":     {2023: ("2023-04-10","2023-04-23"), 2024: ("2024-03-29","2024-04-11"),
                   2025: ("2025-03-18","2025-03-31"), 2026: ("2026-03-07","2026-03-20")},
    "ASHADAM":    {2023: ("2023-06-19","2023-07-17"), 2024: ("2024-07-07","2024-08-04"),
                   2025: ("2025-06-26","2025-07-24"), 2026: ("2026-07-15","2026-08-12")},
    "RAKHI":      {2023: ("2023-08-25","2023-08-31"), 2024: ("2024-08-13","2024-08-19"),
                   2025: ("2025-08-03","2025-08-09"), 2026: ("2026-08-22","2026-08-28")},
    "DUSSEHRA":   {2023: ("2023-10-07","2023-10-24"), 2024: ("2024-09-25","2024-10-12"),
                   2025: ("2025-09-15","2025-10-02"), 2026: ("2026-10-03","2026-10-20")},
    "DIWALI":     {2023: ("2023-11-06","2023-11-12"), 2024: ("2024-10-25","2024-10-31"),
                   2025: ("2025-10-17","2025-10-23"), 2026: ("2026-11-02","2026-11-08")},
    "CHRISTMAS":  {2023: ("2023-12-11","2023-12-25"), 2024: ("2024-12-11","2024-12-25"),
                   2025: ("2025-12-11","2025-12-25"), 2026: ("2026-12-11","2026-12-25")},
}