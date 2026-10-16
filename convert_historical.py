"""
convert_historical.py — load your existing Excel history in one go, on your own
computer (much faster than pushing 100 MB files through the browser).

It uses exactly the same checks, column mapping and "add, never wipe" merge as the
Upload page, so the result is identical to uploading every file there.

USAGE
  1. Edit FILES below (paths to your Excel files). Order doesn't matter.
  2. From this folder run:
        python convert_historical.py --local     # build into ks_data/ (nothing leaves your PC)
        python convert_historical.py             # upload straight to GitHub (needs secrets.toml)
  3. With --local: copy the ks_data/master folder into your private GitHub DATA repo
     (keep the same folder layout) and push it:
        git add master && git commit -m "historical load" && git push
     Then open the app — the Upload page / status bar will show the loaded data.

Safe to re-run: files for dates already loaded just replace those same dates.
"""
import os
import sys
import time
from pathlib import Path

if "--local" in sys.argv:
    os.environ["KS_FORCE_LOCAL"] = "1"

import masterstore
from ingest import validate_and_load

DESK = Path.home() / "Desktop" / "Kasam Selections"      # <- change to the folder holding your Excel files
FILES = {
    "DSR": [DESK / f"{m}-2026 STORE SALE.xlsx"
            for m in ("JAN", "FEB", "MAR", "APRIL", "MAY", "JUNE", "JULY", "AUG", "SEP")]
           + [DESK / "28 SEP TO 07-OCT-2026 STORE SALE.xlsx"],
    "GRC": [DESK / "KS PURCHASE REPORT jan to 13-OCT 2026.xlsx"],
    "DCO": [DESK / "DCO REPORT jan to 28-sep-2026.xlsx",
            DESK / "DCO REPORT 28-SEP TO 07-OCT-2026.xlsx"],
    "SMR": [DESK / "SOH REPORT.xlsx"],
}


def main():
    import storage
    print(f"Storage backend: {storage.backend_name()}\n")
    for report, paths in FILES.items():
        for p in paths:
            p = Path(p)
            if not p.exists():
                print(f"[{report}] NOT FOUND, skipped: {p}")
                continue
            t = time.time()
            print(f"[{report}] reading {p.name} …", end=" ", flush=True)
            df, err = validate_and_load(str(p), report)
            if err:
                print(f"REJECTED — {err}")
                continue
            res = masterstore.commit_upload(masterstore.prepare_upload(report, df), uploaded_by="historical load")
            print(f"{len(df):,} rows in {time.time() - t:.0f}s → {report} total {res['total_rows']:,}")
    print("\nDone.")


if __name__ == "__main__":
    main()
