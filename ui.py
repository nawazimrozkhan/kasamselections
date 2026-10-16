"""
ui.py — the KFSI look (Qlik Sense style, IBM Plex, KPI rings, compact tables)
and the small HTML helpers every page uses.
"""
import html
import re

import streamlit as st

import config

CSS = r"""<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');
html,body,[class*="css"]{font-family:'IBM Plex Sans',sans-serif;color:#1a2024}
.stApp{background:#eef1f3}
.block-container{padding:1.1rem 1.6rem 1.6rem !important;max-width:100% !important}
section[data-testid="stSidebar"]{background:#fbfbfa;border-right:1px solid #d3d9dc}
section[data-testid="stSidebar"] .block-container{background:#fbfbfa;padding:0.85rem 0.85rem !important}
div[data-testid="stHorizontalBlock"]{gap:8px !important;align-items:stretch}
.appbar{display:flex;align-items:center;justify-content:space-between;background:#1a2024;
        color:#cdd3d6;padding:7px 16px;margin:0 -1.6rem 16px;font-size:11px;
        letter-spacing:.4px;border-bottom:2px solid #008060}
.appbar b{color:#fff;font-weight:600}
.appbar .crumb{color:#7d8a92}
.appbar .crumb::after{content:" / ";color:#4f5b63}
.kpi{background:#fff;border:1px solid #d3d9dc;border-radius:8px;padding:12px 14px 12px;height:100%;display:flex;align-items:center;gap:12px}
.kpi-ring{position:relative;width:56px;height:56px;flex-shrink:0;border-radius:50%}
.kpi-ring::before{content:"";position:absolute;inset:6px;background:#fff;border-radius:50%}
.kpi-ring-val{position:relative;z-index:1;width:100%;height:100%;display:flex;align-items:center;justify-content:center;font-size:9px;font-weight:700;font-family:'IBM Plex Mono',monospace}
.kpi-body{min-width:0;flex:1}
.kpi-bar{display:none}
.kpi-lbl{font-size:9.5px;color:#4f5b63;text-transform:uppercase;letter-spacing:.9px;font-weight:600;margin-bottom:3px}
.kpi-val{font-size:17px;font-weight:600;line-height:1.1;font-family:'IBM Plex Mono',monospace;font-feature-settings:"tnum"}
.kpi-sub{font-size:10px;color:#7d8a92;margin-top:3px}
.kpi-gp{font-size:10.5px;font-weight:600;padding:1px 6px;border-radius:2px;margin-top:6px;display:inline-block;font-family:'IBM Plex Mono',monospace}
.kpi-pos{background:#e0ede8;color:#1a7a52}
.kpi-neg{background:#f3e3e0;color:#b03a2e}
.panel{background:#fff;border:1px solid #d3d9dc;border-radius:3px;padding:13px 15px}
.panel-title{font-size:10px;color:#4f5b63;text-transform:uppercase;letter-spacing:.9px;font-weight:600;
             padding-bottom:8px;border-bottom:1px solid #e8eaec;margin-bottom:11px}
table{border-collapse:collapse;width:100%}
thead tr{background:#f0f2f3}
th{padding:6px 10px;font-size:9px;color:#4f5b63;text-transform:uppercase;letter-spacing:.7px;
   font-weight:600;text-align:left;border-bottom:1px solid #d3d9dc;white-space:nowrap}
td{padding:6px 10px;color:#262b2f;border-bottom:1px solid #eef0f1;font-size:11.5px}
tr:last-child td{border-bottom:none}
tr:hover td{background:#f5f8f7}
.mono{font-family:'IBM Plex Mono',monospace;font-size:11px;font-feature-settings:"tnum"}
.tr{text-align:right}.fw7{font-weight:600}.fw8{font-weight:700}
.gp{border-radius:2px;padding:1px 5px;font-size:10px;font-weight:600;font-family:'IBM Plex Mono',monospace;white-space:nowrap}
.gp-g{background:#e0ede8;color:#1a7a52}
.gp-r{background:#f3e3e0;color:#b03a2e}
.gp-n{background:#eef0f1;color:#7d8a92}
.tag-lfl{background:#e4ecf3;color:#1f4e79;border-radius:2px;padding:1px 5px;font-size:9px;font-weight:600;letter-spacing:.3px}
.tag-nlfl{background:#f3ecdd;color:#8a5a1e;border-radius:2px;padding:1px 5px;font-size:9px;font-weight:600;letter-spacing:.3px}
.chip{display:inline-block;border-radius:2px;padding:1px 7px;font-size:10px;font-weight:600;letter-spacing:.2px}
.bt{background:#eef0f1;border-radius:2px;height:4px;overflow:hidden;margin-top:3px}
.bf{height:4px}
.bg{border-radius:2px;padding:1px 5px;font-size:10px;font-weight:600;font-family:'IBM Plex Mono',monospace}
.ph-wrap{display:flex;align-items:baseline;gap:9px;margin-bottom:13px;padding-bottom:9px;border-bottom:1px solid #d3d9dc}
.ph-title{font-size:14.5px;font-weight:600;color:#1a2024;text-transform:uppercase;letter-spacing:.4px}
.ph-sub{font-size:11px;color:#7d8a92}
.ph-badge{background:#008060;color:#fff;border-radius:2px;padding:2px 8px;font-size:9.5px;font-weight:600;letter-spacing:.3px}
.tgt-bar-wrap{background:#eef0f1;border-radius:2px;height:5px;overflow:hidden;margin-top:2px}
.tgt-bar-fill{height:5px;border-radius:2px}
div[role="radiogroup"] label{font-size:11.5px !important;padding:4px 2px !important;color:#4f5b63 !important;
    font-family:'IBM Plex Mono',monospace !important;letter-spacing:.2px}
div[role="radiogroup"] label:hover{color:#008060 !important}
div[data-baseweb="select"]>div{background:#fff !important;border-color:#d3d9dc !important;
    font-size:11.5px !important;border-radius:3px !important}
.stDownloadButton>button{background:#1a2024 !important;color:#fff !important;border:none !important;
    border-radius:3px !important;font-size:11px !important;font-weight:600 !important;
    padding:6px 12px !important;width:100%;letter-spacing:.3px}
.stDownloadButton>button:hover{background:#008060 !important}
.stButton>button{border-radius:3px !important;font-size:11px !important;font-weight:600 !important}
.login-wrap{max-width:360px;margin:70px auto 0;background:#fff;border:1px solid #d3d9dc;
            border-radius:3px;padding:32px 28px;border-top:3px solid #008060}

.scroll{max-height:340px;overflow:auto}
.nav-note{font-size:9px;color:#7d8a92;line-height:1.7}
.muted{color:#7d8a92;font-size:11px}
.warn-box{background:#f3ecdd;border:1px solid #d8b873;border-radius:3px;padding:8px 12px;font-size:11.5px;color:#7a4a10}
.ok-box{background:#e0ede8;border:1px solid #9cc7b2;border-radius:3px;padding:8px 12px;font-size:11.5px;color:#1a7a52}
.sbar{background:#eef0f1;border-radius:2px;height:5px;width:90px;display:inline-block;vertical-align:middle;overflow:hidden}
.sbar>i{display:block;height:5px;background:#008060}
button[data-baseweb="tab"]{font-family:'IBM Plex Mono',monospace !important;font-size:11px !important;letter-spacing:.3px}
</style>"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


# ── formatters ────────────────────────────────────────────────────────────────
def _num(n) -> float:
    try:
        f = float(n)
    except (TypeError, ValueError):
        return 0.0
    return 0.0 if f != f else f            # NaN -> 0


def fmt(n) -> str:
    """Indian-grouped rupees: 1234567 -> ₹12,34,567 (0 / missing -> —)."""
    n = round(_num(n))
    if n == 0:
        return "—"
    s = str(abs(int(n)))
    if len(s) <= 3:
        r = s
    else:
        r, s = s[-3:], s[:-3]
        while len(s) > 2:
            r, s = s[-2:] + "," + r, s[:-2]
        r = s + "," + r
    return ("₹" if n >= 0 else "-₹") + r


def fmt_qty(n) -> str:
    n = round(_num(n))
    if n == 0:
        return "—"
    s = str(abs(int(n)))
    if len(s) <= 3:
        r = s
    else:
        r, s = s[-3:], s[:-3]
        while len(s) > 2:
            r, s = s[-2:] + "," + r, s[:-2]
        r = s + "," + r
    return ("" if n >= 0 else "-") + r


def fmt_pct(p, digits=1) -> str:
    if p is None or p != p:
        return "—"
    return f"{p:.{digits}f}%"


def esc(x) -> str:
    return html.escape(str(x))


# ── html primitives ───────────────────────────────────────────────────────────
def R(markup: str):
    safe = "\n".join(line.lstrip() for line in markup.split("\n"))
    st.markdown(safe, unsafe_allow_html=True)


def spacer(px=10):
    R(f"<div style='height:{px}px'></div>")


def ph(title, sub="", badge_txt=""):
    b = f'<span class="ph-badge">{esc(badge_txt)}</span>' if badge_txt else ""
    R(f'<div class="ph-wrap"><span class="ph-title">{esc(title)}</span>{b}<span class="ph-sub">{esc(sub)}</span></div>')


def panel(title, body_html):
    R(f'<div class="panel"><div class="panel-title">{esc(title)}</div>{body_html}</div>')


def gp_pill(g, label=""):
    """Growth pill: green up / red down / grey N/A (no base to compare)."""
    if g is None:
        return '<span class="gp gp-n">N/A</span>'
    cls = "gp-g" if g >= 0 else "gp-r"
    sym = "▲" if g >= 0 else "▼"
    lab = f" {esc(label)}" if label else ""
    return f'<span class="gp {cls}">{sym} {abs(g):.1f}%{lab}</span>'


def kpi_card(label, value, sub, color="#1a2024", growth_html=""):
    m = re.search(r"([▲▼])\s*([\d.]+)%", growth_html)
    if m:
        fill = min(float(m.group(2)), 100)
        ring = "#1a7a52" if m.group(1) == "▲" else "#b03a2e"
    else:
        fill, ring = 100, color
    deg = fill / 100 * 360
    R(f"""<div class="kpi">
<div class="kpi-ring" style="background:conic-gradient({ring} {deg}deg, #e8eaec {deg}deg)"><div class="kpi-ring-val" style="color:{ring}">{fill:.0f}%</div></div>
<div class="kpi-body"><div class="kpi-lbl">{esc(label)}</div><div class="kpi-val" style="color:{color}">{esc(value)}</div>
<div class="kpi-sub">{esc(sub)}</div>{growth_html}</div></div>""")


def kpi_growth_html(g, label):
    if g is None:
        return ""
    cls = "kpi-pos" if g >= 0 else "kpi-neg"
    sym = "▲" if g >= 0 else "▼"
    return f'<div class="kpi-gp {cls}">{sym} {abs(g):.1f}% {esc(label)}</div>'


def html_table(df, columns, max_height=True, empty="No data for this selection."):
    """columns: list of (header, key, kind) where kind in
    text | qty | money | pct | share | rank. Renders the compact KFSI table."""
    if df is None or len(df) == 0:
        return f'<div class="muted" style="padding:10px 2px">{esc(empty)}</div>'
    head = "".join(
        f'<th class="{"tr" if k in ("qty","money","pct","share") else ""}">{esc(h)}</th>'
        for h, _, k in columns)
    max_share = float(df["SHARE"].max()) if "SHARE" in df.columns and len(df) else 0
    rows = []
    for i, (_, r) in enumerate(df.iterrows(), start=1):
        tds = []
        for _, key, kind in columns:
            v = r.get(key) if key != "#" else i
            if kind == "rank":
                tds.append(f'<td class="mono" style="color:#7d8a92">{i}</td>')
            elif kind == "money":
                tds.append(f'<td class="mono tr fw7">{fmt(v)}</td>')
            elif kind == "qty":
                tds.append(f'<td class="mono tr">{fmt_qty(v)}</td>')
            elif kind == "pct":
                tds.append(f'<td class="mono tr">{fmt_pct(v)}</td>')
            elif kind == "share":
                w = (float(v) / max_share * 100) if max_share else 0
                tds.append(f'<td class="tr"><span class="mono">{float(v):.1f}%</span> '
                           f'<span class="sbar"><i style="width:{w:.0f}%"></i></span></td>')
            else:
                tds.append(f"<td>{esc(v)}</td>")
        rows.append("<tr>" + "".join(tds) + "</tr>")
    table = f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    return f'<div class="scroll">{table}</div>' if max_height else table


def heat_table(df, columns, heat_cols=None, max_height=True,
               empty="No data for this selection.", **_):
    """Like html_table, but numeric cells get a heat-map background.
    columns: list of (header, key, kind); kind in text|qty|money|pct|share|rank.
    heat_cols: keys to colour (default: every money/qty/pct column).
    Positive values -> green, negative -> red, intensity relative to the
    column's largest absolute value."""
    if df is None or len(df) == 0:
        return f'<div class="muted" style="padding:10px 2px">{esc(empty)}</div>'
    numeric = ("qty", "money", "pct", "share")
    if heat_cols is None:
        heat_cols = [k for _, k, kind in columns if kind in ("qty", "money", "pct")]
    col_max = {}
    for k in heat_cols:
        if k in df.columns:
            vals = [abs(_num(x)) for x in df[k]]
            col_max[k] = max(vals) if vals else 0.0
    head = "".join(
        f'<th class="{"tr" if kind in numeric else ""}">{esc(h)}</th>'
        for h, _, kind in columns)
    rows = []
    for i, (_, r) in enumerate(df.iterrows(), start=1):
        tds = []
        for _, key, kind in columns:
            v = r.get(key) if key != "#" else i
            if kind == "rank":
                tds.append(f'<td class="mono" style="color:#7d8a92">{i}</td>')
                continue
            if kind == "money":
                txt, cls = fmt(v), "mono tr fw7"
            elif kind == "qty":
                txt, cls = fmt_qty(v), "mono tr"
            elif kind == "pct":
                txt, cls = fmt_pct(v), "mono tr"
            elif kind == "share":
                txt, cls = fmt_pct(_num(v)), "mono tr"
            else:
                tds.append(f"<td>{esc(v)}</td>")
                continue
            style = ""
            mx = col_max.get(key, 0.0)
            f = _num(v)
            if mx and f:
                a = 0.07 + 0.5 * min(abs(f) / mx, 1.0)
                rgb = "0,128,96" if f > 0 else "176,58,46"
                style = f' style="background:rgba({rgb},{a:.2f})"'
            tds.append(f'<td class="{cls}"{style}>{txt}</td>')
        rows.append("<tr>" + "".join(tds) + "</tr>")
    table = f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    return f'<div class="scroll">{table}</div>' if max_height else table
