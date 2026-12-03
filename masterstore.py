"""
masterstore.py - the "frozen + rolling" master data layer.

Layout (inside the storage backend):
    master/<REPORT>/<YYYY-MM>.parquet     one file per month (SMR: current.parquet)
    master/_status.json                   manifest: rows/dates/version per report
    backups/<REPORT>/<part>_<stamp>.parquet   copy taken BEFORE any overwrite
    analysis/<REPORT>/<YYYY-MM>.parquet   small aggregated tables the pages load

Why monthly files: a daily upload only rewrites the month it belongs to, past
months stay frozen byte-for-byte, and no single file ever approaches GitHub's
100 MB file limit.
"""
import json
from datetime import datetime, timedelta, timezone

import pandas as pd

import analysis
import config
import storage
from ingest import (bytes_to_df, df_to_bytes, merge_with_master, plan_merge)
from schema import REPORTS

_ANALYSIS_DIR = getattr(config, "ANALYSIS_DIR", "analysis")
IST = timezone(timedelta(hours=5, minutes=30))     # the server clock is UTC


# -- paths --------------------------------------------------------------------
def _part_path(report, part):
    return f"{config.MASTER_DIR}/{report}/{part}.parquet"


def _backup_path(report, part, stamp):
    return f"{config.BACKUP_DIR}/{report}/{part}_{stamp}.parquet"


def _analysis_path(report, part):
    return f"{_ANALYSIS_DIR}/{report}/{part}.parquet"


# -- status manifest ----------------------------------------------------------
def read_status() -> dict:
    raw = storage.read(config.STATUS_FILE)
    if not raw:
        return {}
    try:
        return json.loads(raw.decode("utf-8"))
    except Exception:
        return {}


def _write_status(status: dict):
    storage.write(config.STATUS_FILE, json.dumps(status, indent=2).encode("utf-8"),
                  "update data status")


def data_version(report: str) -> str:
    """Changes whenever that report's data changes - used as the cache key."""
    return str(read_status().get(report, {}).get("version", "none"))


# -- reading ------------------------------------------------------------------
def list_parts(report: str):
    return sorted(n[:-8] for n in storage.list_dir(f"{config.MASTER_DIR}/{report}")
                  if n.endswith(".parquet"))


def read_part(report: str, part: str, columns=None):
    return bytes_to_df(storage.read(_part_path(report, part)), columns=columns)


def load_report(report: str, columns=None) -> pd.DataFrame:
    """Whole history of a report (all months concatenated)."""
    frames = [read_part(report, p, columns) for p in list_parts(report)]
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def load_items(report: str, start=None, end=None, columns=None) -> pd.DataFrame:
    """Barcode-level rows for [start, end] (inclusive) - only the needed month files are read."""
    dc = REPORTS[report]["date_col"]
    parts = list_parts(report)
    ranged = bool(dc and (start or end))
    if ranged:
        lo = pd.Timestamp(start).strftime("%Y-%m") if start else "0000"
        hi = pd.Timestamp(end).strftime("%Y-%m") if end else "9999"
        parts = [p for p in parts if lo <= p <= hi]
    cols = None
    if columns:
        cols = list(columns)
        if dc and dc not in cols:
            cols.append(dc)
    frames = []
    for p in parts:
        f = read_part(report, p, columns=cols)
        if f.empty:
            continue
        if ranged and dc in f.columns:
            m = pd.Series(True, index=f.index)
            if start:
                m &= f[dc] >= pd.Timestamp(start)
            if end:
                m &= f[dc] < pd.Timestamp(end).normalize() + pd.Timedelta(days=1)
            f = f[m]
        frames.append(f)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# -- analysis tables (small per-month aggregates the pages actually load) -----
def list_analysis_parts(report: str):
    return sorted(n[:-8] for n in storage.list_dir(f"{_ANALYSIS_DIR}/{report}") if n.endswith(".parquet"))


def analysis_stale(report: str) -> bool:
    """True when the month files of the master and of the analysis tables differ."""
    master = list_parts(report)
    return bool(master) and master != list_analysis_parts(report)


def _write_analysis(report, part, raw_part):
    if raw_part is None or raw_part.empty:
        return
    a = analysis.build(report, raw_part)
    storage.write(_analysis_path(report, part), df_to_bytes(a), f"analysis {report} {part}")


def _try_write_analysis(report, part, raw_part):
    """Never lets an analysis problem break an upload. On failure the old analysis file is
    removed so analysis_stale() flags it and the app rebuilds / shows the error."""
    try:
        _write_analysis(report, part, raw_part)
        return None
    except Exception as e:
        try:
            storage.delete(_analysis_path(report, part), "drop stale analysis")
        except Exception:
            pass
        return f"{report} {part}: {type(e).__name__}: {e}"


def rebuild_analysis(report: str):
    master = list_parts(report)
    for part in master:
        _write_analysis(report, part, read_part(report, part))
    for p in list_analysis_parts(report):
        if p not in master:
            storage.delete(_analysis_path(report, p), "remove orphan analysis")


def load_analysis(report: str) -> pd.DataFrame:
    frames = [bytes_to_df(storage.read(_analysis_path(report, p))) for p in list_analysis_parts(report)]
    frames = [f for f in frames if not f.empty]
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


# -- writing ------------------------------------------------------------------
def _split_by_month(new_df: pd.DataFrame, report: str):
    spec = REPORTS[report]
    if spec["mode"] == "snapshot":
        return {"current": new_df}
    months = new_df[spec["date_col"]].dt.strftime("%Y-%m")
    return {m: g.copy() for m, g in new_df.groupby(months)}


def prepare_upload(report: str, new_df: pd.DataFrame) -> dict:
    """Read the affected months and describe what committing would do. Nothing
    is written. The result is passed to commit_upload()."""
    parts = _split_by_month(new_df, report)
    old = {p: read_part(report, p) for p in parts}
    old_all = pd.concat([o for o in old.values() if not o.empty], ignore_index=True) \
        if any(not o.empty for o in old.values()) else None
    plan = plan_merge(new_df, old_all, report)
    plan["parts"] = sorted(parts)
    return {"report": report, "parts": parts, "old": old, "plan": plan}


def _prune_backups(report: str, part: str):
    names = [n for n in storage.list_dir(f"{config.BACKUP_DIR}/{report}")
             if n.startswith(part + "_")]
    for n in sorted(names)[:-config.KEEP_BACKUPS]:
        storage.delete(f"{config.BACKUP_DIR}/{report}/{n}", "prune old backup")


def commit_upload(prepared: dict, uploaded_by: str = "") -> dict:
    """Backup each existing month file, write the merged one (+ its analysis table), update status."""
    report = prepared["report"]
    spec = REPORTS[report]
    stamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
    written = []
    written_info = {}
    analysis_errors = []
    spec_dc = spec["date_col"] or "SNAPSHOT_DATE"

    for part, new_part in prepared["parts"].items():
        old = prepared["old"][part]
        if not old.empty:                                     # backup BEFORE overwrite
            storage.write(_backup_path(report, part, stamp), df_to_bytes(old),
                          f"backup {report} {part}")
        merged = merge_with_master(new_part, old if not old.empty else None, report)
        storage.write(_part_path(report, part), df_to_bytes(merged),
                      f"{report} {part} +{len(new_part)} rows")
        err = _try_write_analysis(report, part, merged)
        if err:
            analysis_errors.append(err)
        written.append((part, len(merged)))
        written_info[part] = {"rows": int(len(merged)), "min": str(merged[spec_dc].min().date()),
                              "max": str(merged[spec_dc].max().date())}
        if not old.empty:
            _prune_backups(report, part)

    # refresh manifest - only the month files we just wrote are measured; the rest
    # keep what the manifest already knew (no re-download of frozen months)
    dc = spec["date_col"] or "SNAPSHOT_DATE"
    status = read_status()
    old_parts = dict(status.get(report, {}).get("parts", {}))
    if spec["mode"] == "snapshot":
        old_parts = {}
    for part, rows in written_info.items():
        old_parts[part] = rows
    for p in list_parts(report):                       # month files the manifest has never seen
        if p not in old_parts:
            d = read_part(report, p, columns=[dc])
            if not d.empty:
                old_parts[p] = {"rows": int(len(d)), "min": str(d[dc].min().date()), "max": str(d[dc].max().date())}
    old_parts = {p: v for p, v in old_parts.items() if "min" in v}
    mins = [v["min"] for v in old_parts.values()]
    maxs = [v["max"] for v in old_parts.values()]
    status[report] = {
        "version": datetime.now().isoformat(),
        "rows": int(sum(v["rows"] for v in old_parts.values())),
        "min_date": min(mins) if mins else None,
        "max_date": max(maxs) if maxs else None,
        "last_upload": datetime.now(IST).strftime("%d %b %Y %I:%M %p"),
        "uploaded_by": uploaded_by,
        "parts": old_parts,
    }
    _write_status(status)
    return {"written": written, "total_rows": status[report]["rows"],
            "analysis_errors": analysis_errors}


def list_backups(report: str):
    return storage.list_dir(f"{config.BACKUP_DIR}/{report}")


def restore_backup(report: str, backup_name: str):
    """Put a backed-up month file back as the live one (current live file is
    itself backed up first), and rebuild that month's analysis table."""
    part = backup_name.rsplit("_", 2)[0]
    data = storage.read(f"{config.BACKUP_DIR}/{report}/{backup_name}")
    if not data:
        raise FileNotFoundError(backup_name)
    cur = storage.read(_part_path(report, part))
    if cur:
        stamp = datetime.now(IST).strftime("%Y%m%d_%H%M%S")
        storage.write(_backup_path(report, part, stamp), cur, f"backup {report} {part} before restore")
    storage.write(_part_path(report, part), data, f"restore {report} {part} from {backup_name}")
    _try_write_analysis(report, part, bytes_to_df(data))
    # force status refresh
    status = read_status()
    status.setdefault(report, {})["version"] = datetime.now().isoformat()
    _write_status(status)
