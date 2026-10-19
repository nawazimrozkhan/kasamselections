"""
convert_historical.py — load your existing Excel history in one go, on your own
computer (much faster than pushing 100 MB files through the browser).

It uses exactly the same checks, column mapping and "add, never wipe" merge as the
Upload page, so the result is identical to uploading every file there.

USAGE
  python convert_historical.py --git                 # upload straight to the GitHub data repo
                                                     #   (stops with an error if GitHub isn't configured)
  python convert_historical.py --local               # build into ks_data/ (nothing leaves your PC)
  python convert_historical.py                       # whatever the app would use (GitHub if configured)

  Optional filters (handy after adding a column — re-process only what you need):
  python convert_historical.py --git --report DSR            # only DSR files
  python convert_historical.py --git --report DSR DCO        # DSR and DCO
  python convert_historical.py --git --only AUG              # only files with "AUG" in the file name
  python convert_historical.py --git --report DSR --only SEP

GITHUB SETUP (once): put these 3 lines (uncommented) in .streamlit/secrets.toml
  GITHUB_TOKEN  = "github_pat_..."
  GITHUB_REPO   = "owner/repo"
  GITHUB_BRANCH = "main"

Safe to re-run: files for dates already loaded just replace those same dates;
dates that are NOT in the files you give here are left untouched.
"""
import argparse
import os
import sys
import time
from pathlib import Path

ap = argparse.ArgumentParser(description="Bulk-load historical Excel files into the master store.")
ap.add_argument("--local", action="store_true", help="write to local ks_data/ only")
ap.add_argument("--git", action="store_true", help="require the GitHub backend (error if not configured)")
ap.add_argument("--report", nargs="+", choices=["DSR", "GRC", "DCO", "SMR"],
                help="process only these report types")
ap.add_argument("--only", metavar="TEXT", help="process only files whose name contains TEXT (case-insensitive)")
args = ap.parse_args()

if args.local and args.git:
    ap.error("use either --local or --git, not both")
if args.local:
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
    backend = storage.backend_name()
    print(f"Storage backend: {backend}\n")

    if args.git and backend != "GitHub":
        print("ERROR: --git was requested but the GitHub backend is not active.\n"
              "  GITHUB_TOKEN and GITHUB_REPO must be set (uncommented) in .streamlit/secrets.toml\n"
              "  or as environment variables. Nothing was written.")
        sys.exit(1)
    if not args.local and not args.git and backend != "GitHub":
        print("NOTE: GitHub is not configured, so this run writes to the local ks_data/ folder only.\n")

    for report, paths in FILES.items():
        if args.report and report not in args.report:
            continue
        for p in paths:
            p = Path(p)
            if args.only and args.only.lower() not in p.name.lower():
                continue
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
            for e in res.get("analysis_errors", []):
                print(f"    analysis warning: {e}")
    print("\nDone.")


if __name__ == "__main__":
    main()
