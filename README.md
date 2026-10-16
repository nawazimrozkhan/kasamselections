# KSSI — Kasam Selections Sales Intelligence

KFSI-style app (same look, login, roles, admin) for **Kasam Selections**.
Pages: **01 Purchase · 02 Dispatch · 03 Sale · 04 Stock · 05 Upload · 06 Admin**.
Every content page has DAILY / WTD / MTD / YTD / FESTIVAL views, Division / Section /
Department filters, Top-N / Bottom-N (N editable in the sidebar), category breakdowns.

Everything brand-specific (name, logo path, store-name rules, festival calendar,
secrets keys) is in **`config.py`**. Nothing is hard-coded elsewhere.

## How data works (frozen + rolling, add-never-wipe)
- Four daily reports: **DSR** (sale), **GRC** (purchase), **DCO** (dispatch), **SMR** (stock).
- Stored as one parquet file **per month** (`master/DSR/2026-09.parquet` …). Past months stay
  frozen; an upload only touches the month(s) it belongs to.
- New rows are **added**. Re-uploading dates already loaded replaces *only those dates*.
  Everything else is untouched. If a file looks partial (far fewer rows than stored for the
  same dates) the Upload page warns before saving.
- **Backup before every overwrite** (`backups/<REPORT>/<month>_<time>.parquet`, newest 5 per
  month kept). Admin → Data & Backups can restore one.
- SMR is a stock *snapshot*: the newest upload becomes current (old one backed up).
- **Fast by design:** every upload also writes a small *analysis table* per month
  (`analysis/DSR/2026-09.parquet` …: totals by date × store × party × division × section × department,
  3×–80× smaller than the barcode-level history). All overview pages read only those, so the app opens in
  seconds and uses ~150 MB. The barcode-level history stays in `master/` (nothing deleted) and is read —
  only for the months chosen — by the **Items** tabs when you tick "Load barcode-level data".
- Storage = a private GitHub repo (no card, no Google Cloud). Without GitHub secrets the app
  uses a local `ks_data/` folder (fine for testing; not for Streamlit Cloud).

## Setup (one time)

### 1. Supabase (own project for Selections)
1. https://supabase.com → New project.
2. SQL Editor → paste **`schema.sql`** → Run (4 tables: users, stores, login_logs, sessions).
3. Project Settings → API → copy **Project URL** and the **`service_role`** key.
   The service_role key is a master key — keep it only in secrets, never in the repo.

### 2. GitHub data repo + token
1. New **private** repo, e.g. `kasam-selections-data` (empty is fine).
2. https://github.com/settings/tokens?type=beta → Generate new token → *Only select repositories*
   → that repo → Permissions → **Contents: Read and write**. Copy the token.

### 3. Secrets
Copy `.streamlit/secrets.toml.example` → `.streamlit/secrets.toml` and fill `SUPABASE_URL`,
`SUPABASE_KEY`, `GITHUB_TOKEN`, `GITHUB_REPO`. (`secrets.toml` is git-ignored.)

### 4. Install + first logins
```bash
pip install -r requirements.txt
python seed_admin.py nawaz ADMIN        # asks for a password
python seed_admin.py md MANAGEMENT      # or ADMIN — your choice
```
More users later: Admin → Users.

### 5. Load your existing history (once)
Edit the file paths at the top of `convert_historical.py`, then:
```bash
python convert_historical.py            # straight to GitHub (uses secrets.toml)
# or, to keep it on your PC first:
python convert_historical.py --local    # writes ks_data/master/...  → copy that folder
                                        # into your data repo, git add/commit/push
```
It uses the same checks and merge as the Upload page.

### 6. Run
```bash
streamlit run app.py
```
Admin → Stores → **Sync stores from data**, then fill cluster / area / SFT / rent / opening date.

### 7. Deploy (Streamlit Community Cloud)
Push this folder to a **separate private code repo** (not the data repo), create the app at
share.streamlit.io, and paste your `secrets.toml` into the app's Secrets box.

## Daily routine
Each morning: **05 · UPLOAD** → pick the report → drop the Excel → check the summary
("N new rows, M replaced, dates A–B") → **Confirm & save**. Do DSR, GRC, DCO, SMR.
"Check for missed days" lists any date with no data.

## Roles
| Role | Pages | Data |
|---|---|---|
| ADMIN | all incl. Admin | everything |
| MANAGEMENT | 01–05 | everything |
| CLUSTER_MANAGER | 01–04 | only stores of their cluster |
| STORE_MANAGER | 03–04 | only their store (store code = short store name) |
| SALE_UPDATE | 05 only | – |
Extra pages can be granted per user (Admin → Users → Extra pages).

## Things to know
- **Store names are shown exactly as in the data** (e.g. `MAANGALYA SHOPPING MALL PVT LTD-HANAMKONDA`).
  Hanamkonda has three stores of three legal entities — they stay three. Across reports only trivial
  spelling differences are matched (`VARNAM.` = `VARNAM/`, `PVT.LTD` = `PVT LTD`); the DSR spelling is shown.
- **Party = the item's `SUB CATEGORY`**, the same value in DSR, GRC, DCO and SMR (checked on your files:
  identical for every barcode that appears in more than one report). It is *not* the DSR `VENDOR` column
  (that is the internal stock-source entity, e.g. `KASAM SELECTIONS - HO-HYD : MSM-…`) and not GRC
  `SUPPLIER_NAME` (kept only as a reference column).
- **Dispatch destination store** is NOT the DCO `Site Name` (that is only the group entity's HO, e.g.
  `...-HO-HYD`). The real store is typed in **Remarks** (`MSM-BELAGAVI`, `KF-PILERU`, `KPWEDDINGMALL` …).
  The app strips entity prefixes / scan-codes, applies `config.DCO_ALIAS`, fuzzy-matches to the store names
  seen in DSR/SMR, and picks the right legal entity when a town has several (MSM / KF / ONE code, else the
  receiving HO). Unclear free-text goes to `UNSPECIFIED`; `EXCESS` / `EXHIBITION …` are kept as non-store
  buckets (hidden when "Include HO / non-store sites" is unticked). Keep Remarks as `<CODE>-<STORE>`.
- **Date chooser:** DAILY has "Choose a day" + "Compare with" (same weekday last week / previous day).
  Also MONTH (any month), RANGE (any from–to, vs the previous equal period and last year), FESTIVAL,
  and on Sale: STORE-WISE, MATRIX (store × section/department/party heat-map) and TRENDS (7-day average,
  weekday pattern). Sidebar filters: division / section / department / stores / parties.
- **YTD** = financial year to date (from 1 April). "vs LY" shows N/A until last-year data exists.
- **Dispatch value** is at purchase rate; **stock value** is at cost; sale is net amount.
- If Ginesys renames a column, add the new spelling to that field's `aliases` in `schema.py`.

### After updating from an older version
The party now comes from `SUB CATEGORY`, which older loads did not keep. Re-run `convert_historical.py`
once (same files; dates already loaded are simply replaced) — it also builds the analysis tables.
If you ever load barcode-level data another way, Admin → Data & Backups → *Rebuild analysis tables*.

## Tests
`python tests/test_pipeline.py` — builds fake files in the real Ginesys layouts and runs the whole
pipeline + every page tab.
