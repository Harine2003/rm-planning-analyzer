"""Design layer: tokens, global CSS, HTML components and the Plotly theme.

Visual direction: editorial and minimal. Warm paper background, ink text,
one signal colour for risk, serif display type for headlines, mono for codes,
hairline borders and a bento grid of stat blocks.
"""
from __future__ import annotations

import html

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ---------------------------------------------------------------- tokens
INK = "#141414"
MUTED = "#6B6862"
FAINT = "#A39E94"
LINE = "#E2DDD2"
PAPER = "#F4F1EA"
SURFACE = "#FBFAF6"
SIGNAL = "#E8412C"
AMBER = "#E89B2C"
OCHRE = "#D4BE6A"
STEEL = "#7C93A6"
SAGE = "#5E8C6A"
CLAY = "#C9C2B4"
DEEP = "#8E1F12"

STATUS_COLORS = {
    "Not covered": SIGNAL, "PO arrives late": AMBER, "Covered only if PR converted": OCHRE,
    "Covered with PO": STEEL, "Covered by stock": SAGE, "No requirement": CLAY,
}
TCS_COLORS = {"Below TCS": SIGNAL, "Within TCS": SAGE, "Above TCS": STEEL, "No demand": CLAY}
CHECK_COLORS = {"Late": SIGNAL, "On time": SAGE, "Early": STEEL, "Not needed in plan": CLAY}
AGEING_COLORS = {
    "Expired": DEEP, "Revalidate": SIGNAL, "Prioritise": AMBER,
    "Up to 6 months": OCHRE, "Above 6 months": SAGE, "No expiry": CLAY,
}
SLOB_COLORS = {"Non moving": DEEP, "Slow moving": AMBER}

# ---------------------------------------------------------------- plotly theme
pio.templates["paper"] = go.layout.Template(
    layout=dict(
        font=dict(family="Inter, system-ui, sans-serif", size=12, color=MUTED),
        title=dict(font=dict(family="Inter, sans-serif", size=13, color=INK), x=0.012, xanchor="left", y=0.97, yanchor="top"),
        paper_bgcolor=SURFACE,
        plot_bgcolor=SURFACE,
        colorway=[INK, SIGNAL, STEEL, SAGE, AMBER, OCHRE, CLAY],
        xaxis=dict(gridcolor=LINE, linecolor=LINE, zerolinecolor=LINE, tickcolor=LINE, showgrid=False),
        yaxis=dict(gridcolor=LINE, linecolor="rgba(0,0,0,0)", zerolinecolor=LINE, showgrid=True),
        legend=dict(orientation="h", yanchor="bottom", y=1.04, xanchor="right", x=1, title_text="",
                    font=dict(size=11)),
        margin=dict(l=18, r=24, t=56, b=18),
        hoverlabel=dict(bgcolor=INK, font=dict(color="#fff", family="Inter, sans-serif"), bordercolor=INK),
        bargap=0.35,
    )
)
pio.templates.default = "paper"
PLOT_CONFIG = {"displayModeBar": False}


# ---------------------------------------------------------------- CSS
CSS = f"""
<style>
@font-face {{font-family:'Inter';src:url('app/static/inter-latin-400-normal.woff2') format('woff2');font-weight:400;font-display:swap}}
@font-face {{font-family:'Inter';src:url('app/static/inter-latin-500-normal.woff2') format('woff2');font-weight:500;font-display:swap}}
@font-face {{font-family:'Inter';src:url('app/static/inter-latin-600-normal.woff2') format('woff2');font-weight:600;font-display:swap}}
@font-face {{font-family:'Instrument Serif';src:url('app/static/instrument-serif-latin-400-normal.woff2') format('woff2');font-display:swap}}
@font-face {{font-family:'Instrument Serif';font-style:italic;src:url('app/static/instrument-serif-latin-400-italic.woff2') format('woff2');font-display:swap}}
@font-face {{font-family:'JetBrains Mono';src:url('app/static/jetbrains-mono-latin-400-normal.woff2') format('woff2');font-weight:400;font-display:swap}}
@font-face {{font-family:'JetBrains Mono';src:url('app/static/jetbrains-mono-latin-500-normal.woff2') format('woff2');font-weight:500;font-display:swap}}

:root {{
  --ink:{INK}; --muted:{MUTED}; --faint:{FAINT}; --line:{LINE}; --paper:{PAPER};
  --surface:{SURFACE}; --signal:{SIGNAL}; --amber:{AMBER}; --sage:{SAGE}; --steel:{STEEL};
  --serif:'Instrument Serif', Georgia, serif; --sans:'Inter', system-ui, sans-serif;
  --mono:'JetBrains Mono', ui-monospace, monospace;
}}
html, body, [class*="css"], .stApp, button, input, textarea, select {{ font-family: var(--sans) !important; }}
.stApp {{ background: var(--paper); color: var(--ink); }}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stAppDeployButton"], #MainMenu, footer {{ display:none !important; }}
.block-container {{ padding-top: 2.2rem; padding-bottom: 4rem; max-width: 1360px; }}
h1, h2, h3 {{ font-family: var(--sans); letter-spacing: -0.01em; }}

/* Sidebar */
[data-testid="stSidebar"] {{ background: var(--surface); border-right: 1px solid var(--line); }}
[data-testid="stSidebar"] .block-container, [data-testid="stSidebarUserContent"] {{ padding-top: 1.2rem; }}
.side-brand {{ display:flex; align-items:center; gap:10px; margin: 0 0 22px; }}
.side-brand .mark {{ width:30px; height:30px; border-radius:8px; background:var(--ink); color:#fff;
  display:grid; place-items:center; font-family:var(--serif); font-size:19px; font-style:italic; }}
.side-brand .name {{ font-weight:600; font-size:14px; line-height:1.15; }}
.side-brand .name span {{ display:block; font-weight:400; color:var(--muted); font-size:12px; }}
.side-label {{ font-family:var(--mono); font-size:10.5px; letter-spacing:.12em; text-transform:uppercase;
  color:var(--faint); margin: 22px 0 6px; padding-top: 14px; border-top:1px solid var(--line); }}
.side-label.first {{ border-top:none; padding-top:0; margin-top:4px; }}

/* Inputs */
[data-baseweb="select"] > div, [data-baseweb="input"] > div, .stDateInput > div > div, .stNumberInput > div > div {{
  background: var(--surface) !important; border-radius: 10px !important; border-color: var(--line) !important; }}
[data-baseweb="tag"] {{ background: var(--ink) !important; border-radius: 999px !important; }}
.stButton > button, .stDownloadButton > button {{ border-radius: 999px; border:1px solid var(--ink);
  background: transparent; color: var(--ink); font-weight:500; padding: .45rem 1.1rem; transition: all .2s ease; }}
.stButton > button:hover, .stDownloadButton > button:hover {{ background: var(--ink); color: #fff; border-color: var(--ink); }}
.stDownloadButton > button[kind="primary"] {{ background: var(--ink); color:#fff; }}
.stDownloadButton > button[kind="primary"]:hover {{ background: var(--signal); border-color: var(--signal); }}

/* Tabs as a pill segmented control */
[role="tablist"] {{ gap: 4px; background: var(--surface); border:1px solid var(--line); padding:4px;
  border-radius: 999px; width: fit-content; margin-bottom: 1.6rem; box-shadow:none !important; }}
[role="tablist"]::after, [role="tablist"]::before {{ display:none !important; }}
[data-testid="stTab"] {{ height: 34px; padding: 0 16px; border-radius: 999px; background: transparent;
  color: var(--muted); transition: background .2s ease, color .2s ease; display:flex; align-items:center; }}
[data-testid="stTab"] p {{ font-size: 13px !important; font-weight: 500; margin:0; }}
[data-testid="stTab"]:hover {{ color: var(--ink); background: #EFEBE2; }}
[data-testid="stTab"][aria-selected="true"] {{ background: var(--ink); color: #fff; }}
[data-testid="stTab"][aria-selected="true"]:hover {{ background: var(--ink); color:#fff; }}
.react-aria-SelectionIndicator {{ display:none !important; }}
[data-testid="stTabs"] > div:first-child {{ border-bottom: none !important; box-shadow:none !important; }}

/* Dataframes and charts sit on cards */
[data-testid="stDataFrame"] {{ border:1px solid var(--line); border-radius: 14px; overflow:hidden; background: var(--surface); }}
[data-testid="stPlotlyChart"] {{ background: var(--surface); border:1px solid var(--line); border-radius: 18px; overflow:hidden; }}
[data-testid="stExpander"] {{ border-color: var(--line); border-radius: 12px; background: var(--surface); }}

/* Hero */
.hero {{ display:grid; grid-template-columns: 1fr auto; gap: 24px; align-items:end; margin-bottom: 26px; }}
.eyebrow {{ font-family: var(--mono); font-size: 11px; letter-spacing: .14em; text-transform: uppercase; color: var(--muted);
  display:flex; gap:10px; align-items:center; }}
.eyebrow .dot {{ width:7px; height:7px; border-radius:50%; background: var(--signal); box-shadow: 0 0 0 4px rgba(232,65,44,.15);
  animation: pulse 2.2s ease-in-out infinite; }}
@keyframes pulse {{ 50% {{ box-shadow: 0 0 0 7px rgba(232,65,44,.05); }} }}
.headline {{ font-family: var(--serif); font-weight: 400; font-size: clamp(40px, 5.2vw, 72px); line-height: .98;
  letter-spacing: -0.02em; margin: 14px 0 14px; color: var(--ink); max-width: 15ch; }}
.headline em {{ color: var(--signal); font-style: italic; }}
.subline {{ color: var(--muted); font-size: 15px; max-width: 62ch; line-height: 1.55; }}
.subline b {{ color: var(--ink); font-weight: 500; }}
.badge {{ font-family: var(--mono); font-size: 11px; color: var(--muted); border:1px solid var(--line); border-radius: 999px;
  padding: 6px 12px; background: var(--surface); white-space: nowrap; }}

/* Bento stats */
.bento {{ display:grid; grid-template-columns: 1.3fr repeat(5, 1fr); gap: 12px; margin-bottom: 30px; }}
.card {{ background: var(--surface); border: 1px solid var(--line); border-radius: 18px; padding: 18px 18px 16px;
  display:flex; flex-direction:column; justify-content:space-between; min-height: 150px;
  transition: transform .25s ease, box-shadow .25s ease; }}
.card:hover {{ transform: translateY(-2px); box-shadow: 0 10px 30px -18px rgba(20,20,20,.35); }}
.card.dark {{ background: var(--ink); color: #fff; border-color: var(--ink); }}
.card .label {{ font-family: var(--mono); font-size: 10.5px; letter-spacing: .12em; text-transform: uppercase; color: var(--muted); }}
.card.dark .label {{ color: #A9A49A; }}
.card .value {{ font-family: var(--serif); font-size: 42px; line-height: 1; margin: 12px 0 4px; letter-spacing: -0.02em; }}
.card .value small {{ font-family: var(--sans); font-size: 14px; color: var(--muted); margin-left: 4px; letter-spacing: 0; }}
.card.dark .value small {{ color: #A9A49A; }}
.card .note {{ font-size: 12px; color: var(--muted); margin-top: 10px; }}
.card.dark .note {{ color: #C8C3B8; }}
.card .note b {{ color: var(--signal); font-weight: 600; }}
.seg {{ display:flex; height: 6px; border-radius: 999px; overflow: hidden; gap: 2px; margin-top: 12px; }}
.seg span {{ display:block; height: 100%; }}
.legend {{ display:flex; flex-wrap: wrap; gap: 4px 12px; margin-top: 9px; font-size: 11px; color: var(--muted); }}
.legend i {{ display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:5px; }}
.card.dark .legend {{ color: #C8C3B8; }}

/* Section heads */
.section {{ display:flex; align-items: baseline; justify-content: space-between; margin: 8px 0 12px; }}
.section .t {{ font-family: var(--serif); font-weight: 400; font-size: 30px; margin: 0; letter-spacing: -0.01em; }}
.section span {{ font-family: var(--mono); font-size: 11px; color: var(--muted); letter-spacing: .08em; text-transform: uppercase; }}
.hint {{ color: var(--muted); font-size: 13px; line-height: 1.55; margin: -4px 0 16px; max-width: 90ch; }}

/* Action feed */
.feed {{ display:flex; flex-direction:column; gap: 8px; }}
.item {{ display:grid; grid-template-columns: 138px 1.3fr .85fr .75fr 1.9fr; gap: 14px; align-items:center;
  background: var(--surface); border:1px solid var(--line); border-radius: 14px; padding: 13px 16px;
  transition: border-color .2s ease, transform .2s ease; }}
.item:hover {{ border-color: var(--ink); transform: translateX(3px); }}
.pill {{ display:inline-flex; align-items:center; gap:6px; font-size: 11.5px; font-weight: 500; padding: 4px 10px;
  border-radius: 999px; white-space: nowrap; width: fit-content; }}
.pill i {{ width:6px; height:6px; border-radius:50%; display:inline-block; }}
.item .mat {{ font-weight: 500; font-size: 14px; color: var(--ink); }}
.item .code {{ font-family: var(--mono); font-size: 11px; color: var(--faint); margin-top: 2px; }}
.item .k {{ font-family: var(--mono); font-size: 10px; letter-spacing:.1em; text-transform: uppercase; color: var(--faint); }}
.item .v {{ font-size: 14px; color: var(--ink); margin-top: 2px; }}
.item .v.hot {{ color: var(--signal); font-weight: 600; }}
.item .act {{ font-size: 13px; color: var(--muted); line-height: 1.4; }}
.empty {{ border: 1px dashed var(--line); border-radius: 14px; padding: 28px; text-align:center; color: var(--muted); }}

/* Mini stat row */
.stats {{ display:grid; grid-template-columns: repeat(var(--n), 1fr); gap: 10px; margin: 0 0 16px; }}
.stat {{ background: var(--surface); border:1px solid var(--line); border-radius: 14px; padding: 12px 16px; }}
.stat .k {{ font-family: var(--mono); font-size: 10px; letter-spacing:.12em; text-transform: uppercase; color: var(--faint); }}
.stat .v {{ font-family: var(--serif); font-size: 30px; line-height: 1.1; margin-top: 4px; }}
.stat .v.small {{ font-family: var(--sans); font-size: 17px; font-weight: 500; margin-top: 8px; }}

.foot {{ margin-top: 56px; padding-top: 18px; border-top: 1px solid var(--line); display:flex; justify-content: space-between;
  font-family: var(--mono); font-size: 11px; color: var(--faint); letter-spacing: .06em; }}

@media (max-width: 1100px) {{
  .bento {{ grid-template-columns: 1fr 1fr; }}
  .item {{ grid-template-columns: 1fr 1fr; }}
  .hero {{ grid-template-columns: 1fr; }}
}}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------- helpers
def esc(x) -> str:
    return html.escape(str(x))


def money(x: float) -> str:
    x = float(x)
    if abs(x) >= 1e6:
        return f"{x / 1e6:,.2f}M"
    if abs(x) >= 1e3:
        return f"{x / 1e3:,.0f}K"
    return f"{x:,.0f}"


def _tint(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return f"rgba({r},{g},{b},{alpha})"


def pill(label: str, color: str) -> str:
    return (f'<span class="pill" style="background:{_tint(color, .14)};color:{color if color not in (OCHRE, CLAY) else INK}">'
            f'<i style="background:{color}"></i>{esc(label)}</span>')


def segbar(parts: list[tuple[str, float, str]], dark: bool = False, legend: bool = True) -> str:
    total = sum(max(v, 0) for _, v, _ in parts) or 1
    spans = "".join(
        f'<span title="{esc(n)}" style="width:{max(v, 0) / total * 100:.2f}%;background:{c}"></span>'
        for n, v, c in parts if v > 0
    )
    leg = ""
    if legend:
        leg = '<div class="legend">' + "".join(
            f'<span><i style="background:{c}"></i>{esc(n)}</span>' for n, v, c in parts if v > 0) + "</div>"
    return f'<div class="seg">{spans}</div>{leg}'


def section(title: str, meta: str = "") -> None:
    st.markdown(f'<div class="section"><div class="t">{esc(title)}</div><span>{esc(meta)}</span></div>', unsafe_allow_html=True)


def hint(text: str) -> None:
    st.markdown(f'<div class="hint">{text}</div>', unsafe_allow_html=True)


def stats_row(items: list[tuple[str, str]], small: bool = False) -> None:
    cells = "".join(
        f'<div class="stat"><div class="k">{esc(k)}</div><div class="v{" small" if small else ""}">{esc(v)}</div></div>'
        for k, v in items)
    st.markdown(f'<div class="stats" style="--n:{len(items)}">{cells}</div>', unsafe_allow_html=True)
