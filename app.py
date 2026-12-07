"""RM Planning Analyzer: Streamlit front end.

Run locally:
    pip install -r requirements.txt
    streamlit run app.py
"""
from __future__ import annotations

from io import BytesIO

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import ui
from analysis import AGEING_ORDER, PRIORITY_ORDER, SHEETS, Settings, analyze, load_workbook, to_excel, validate
from sample_data import make_sample, to_workbook

st.set_page_config(page_title="RM Planning Analyzer", page_icon="◐", layout="wide")
ui.inject_css()

PRIORITY_FLAG = {"P1 Critical": "🔴", "P2 High": "🟠", "P3 Medium": "🟡", "P4 PO dependent": "🔵",
                 "OK": "🟢", "No demand": "⚪"}
AGEING_FLAG = {"Expired": "🟤", "0 to 30 days": "🔴", "1 to 3 months": "🟠", "3 to 6 months": "🟡",
               "Above 6 months": "🟢", "No expiry": "⚪"}
TCS_FLAG = {"Below TCS": "🔴", "Within TCS": "🟢", "Above TCS": "🔵", "No demand": "⚪"}
SLOB_FLAG = {"Non moving": "🟤", "Slow moving": "🟠"}

NUM = lambda label, fmt="%.0f": st.column_config.NumberColumn(label, format=fmt)  # noqa: E731
DATE = lambda label: st.column_config.DateColumn(label, format="DD MMM YY")  # noqa: E731
TEXT = lambda label, width=None: st.column_config.TextColumn(label, width=width)  # noqa: E731


@st.cache_data(show_spinner=False)
def sample_bytes(planning_date) -> bytes:
    buf = BytesIO()
    to_workbook(make_sample(planning_date), buf)
    return buf.getvalue()


@st.cache_data(show_spinner="Crunching the numbers...")
def run(file_bytes: bytes, cfg: Settings):
    data = load_workbook(BytesIO(file_bytes))
    errors = validate(data)
    if errors:
        return None, errors
    return analyze(data, cfg), []


def chart(fig, height=None):
    if height:
        fig.update_layout(height=height)
    st.plotly_chart(fig, width="stretch", config=ui.PLOT_CONFIG)


def flagged(series: pd.Series, flags: dict) -> pd.Series:
    s = series.astype(str)
    return s.map(lambda v: f"{flags.get(v, '')} {v}".strip())


# --------------------------------------------------------------------------
# Sidebar
# --------------------------------------------------------------------------
with st.sidebar:
    st.markdown('<div class="side-brand"><div class="mark">R</div>'
                '<div class="name">RM Planning<span>Analyzer</span></div></div>', unsafe_allow_html=True)

    st.markdown('<div class="side-label first">Snapshot</div>', unsafe_allow_html=True)
    planning_date = st.date_input("Planning date", value=pd.Timestamp.today().date())
    source = st.radio("Data source", ["Sample data", "Upload my workbook"], horizontal=True)
    uploaded = None
    if source == "Upload my workbook":
        uploaded = st.file_uploader("Excel workbook (.xlsx)", type=["xlsx"])
    st.download_button("Download template", data=sample_bytes(planning_date),
                       file_name="rm_planning_template.xlsx", width="stretch",
                       help="Same layout as the sample data. Replace the rows with your own.")

    st.markdown('<div class="side-label">Planning norms</div>', unsafe_allow_html=True)
    horizon = st.slider("Shortage visibility (days)", 30, 120, 60, step=15)
    tcs_days = st.number_input("TCS norm (days of cover)", 5, 365, 45, step=5)
    tol = st.slider("Excess band above TCS (%)", 0, 200, 50, step=10,
                    help="Cover above TCS × (1 + this %) is shown as Above TCS.")
    slob_days = st.number_input("SLOB threshold (days of cover)", 60, 730, 180, step=30)
    excl_exp = st.toggle("Exclude expired batches from usable stock", value=False)

    st.markdown('<div class="side-label">Reference</div>', unsafe_allow_html=True)
    with st.expander("Workbook format"):
        for sheet, cols in SHEETS.items():
            st.markdown(f"**{sheet}**  \n" + ", ".join(f"`{c}`" for c in cols))
        st.caption("Stock types containing 'Blocked' are excluded from usable stock. QI counts as usable.")

if source == "Upload my workbook" and uploaded is None:
    st.markdown('<div class="eyebrow"><span class="dot"></span>Waiting for data</div>'
                '<div class="headline">Drop in your <em>workbook</em> to begin.</div>'
                '<div class="subline">Use <b>Download template</b> in the sidebar for the exact layout: '
                'four sheets for materials, stock, requirements and open POs.</div>', unsafe_allow_html=True)
    st.stop()

file_bytes = uploaded.getvalue() if uploaded is not None else sample_bytes(planning_date)
cfg = Settings(planning_date=pd.Timestamp(planning_date), horizon_days=horizon, tcs_days=int(tcs_days),
               tcs_tolerance_pct=tol, slob_cover_days=int(slob_days), exclude_expired=excl_exp)
results, errors = run(file_bytes, cfg)
if errors:
    st.error("The workbook could not be read:\n\n" + "\n".join(f"* {e}" for e in errors))
    st.stop()

summary = results["summary"].iloc[0]
shortage, tcs, ageing, slob, proj = (results[k] for k in ["shortage", "tcs", "ageing", "slob", "projection"])
pdate = pd.Timestamp(planning_date)

# --------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------
p1 = int(summary["p1_critical"])
p23 = int(summary["p2_high"] + summary["p3_medium"])
if p1:
    headline = f'<em>{p1}</em> material{"s" if p1 > 1 else ""} run out before a new order can land.'
elif p23:
    headline = f'<em>{p23}</em> material{"s" if p23 > 1 else ""} go short in the next {horizon} days.'
else:
    headline = "No shortages in sight. <em>Good day.</em>"
src_badge = "Sample data · fictional" if source == "Sample data" else (uploaded.name if uploaded else "")
st.markdown(f"""
<div class="hero">
  <div>
    <div class="eyebrow"><span class="dot"></span>RM planning brief · {pdate:%d %b %Y}</div>
    <div class="headline">{headline}</div>
    <div class="subline"><b>{p23}</b> more go short within {horizon} days · TCS adherence <b>{summary['tcs_adherence_pct']:.0f}%</b>
      · <b>{ui.money(summary['near_expiry_value'])}</b> of stock is within 90 days of expiry.</div>
  </div>
  <div class="badge">{ui.esc(src_badge)}</div>
</div>
""", unsafe_allow_html=True)

# Bento stat blocks
pc = shortage["priority"].astype(str).value_counts()
tc = tcs["status"].value_counts()
ab = ageing.groupby("ageing_bucket", observed=False)["stock_value"].sum()
slob_total = summary["slob_value"]
slob_share = slob_total / max(summary["total_stock_value"], 1) * 100
non_moving = slob.loc[slob["slob_class"] == "Non moving", "excess_value"].sum()
slow_moving = slob.loc[slob["slob_class"] == "Slow moving", "excess_value"].sum()

st.markdown(f"""
<div class="bento">
  <div class="card dark">
    <div class="label">RM stock value</div>
    <div class="value">{ui.money(summary['total_stock_value'])}</div>
    {ui.segbar([(b, ab.get(b, 0), ui.AGEING_COLORS[b]) for b in AGEING_ORDER if b != "No expiry"], dark=True)}
  </div>
  <div class="card">
    <div class="label">Shortages · {horizon} d</div>
    <div class="value">{p1 + p23}<small>materials</small></div>
    {ui.segbar([(p, pc.get(p, 0), ui.PRIORITY_COLORS[p]) for p in ["P1 Critical", "P2 High", "P3 Medium", "P4 PO dependent"]])}
  </div>
  <div class="card">
    <div class="label">TCS adherence</div>
    <div class="value">{summary['tcs_adherence_pct']:.0f}<small>%</small></div>
    {ui.segbar([(s, tc.get(s, 0), ui.TCS_COLORS[s]) for s in ["Below TCS", "Within TCS", "Above TCS"]])}
  </div>
  <div class="card">
    <div class="label">Near expiry · 90 d</div>
    <div class="value">{ui.money(summary['near_expiry_value'])}</div>
    <div class="note"><b>{ui.money(summary['expired_value'])}</b> already expired · {ui.money(summary['at_risk_value'])} won't be used in time</div>
  </div>
  <div class="card">
    <div class="label">SLOB excess</div>
    <div class="value">{ui.money(slob_total)}</div>
    {ui.segbar([("Non moving", non_moving, ui.SLOB_COLORS["Non moving"]), ("Slow moving", slow_moving, ui.SLOB_COLORS["Slow moving"])])}
    <div class="note">{slob_share:.1f}% of RM value</div>
  </div>
</div>
""", unsafe_allow_html=True)

tabs = st.tabs(["Today", "Shortages", "Cover vs TCS", "Ageing", "SLOB", "Material", "Export"])
categories = sorted(shortage["category"].unique())


def category_filter(key: str):
    return st.multiselect("Category", categories, default=[], placeholder="All categories", key=key)


def apply_cat(df: pd.DataFrame, cats):
    return df[df["category"].isin(cats)] if cats else df


# --------------------------------------------------------------------------
# Today
# --------------------------------------------------------------------------
with tabs[0]:
    urgent = shortage[shortage["priority"].isin(["P1 Critical", "P2 High"])]
    ui.section("Act today", f"{len(urgent)} materials · P1 and P2")
    if urgent.empty:
        st.markdown('<div class="empty">Nothing urgent. No P1 or P2 shortages in the visibility window.</div>',
                    unsafe_allow_html=True)
    else:
        rows = []
        for r in urgent.head(10).itertuples():
            pr = str(r.priority)
            so = r.stockout_date.strftime("%d %b") if pd.notna(r.stockout_date) else "None"
            eta = r.next_po_eta.strftime("%d %b") if pd.notna(r.next_po_eta) else "No PO"
            rows.append(f"""
            <div class="item">
              <div>{ui.pill(pr, ui.PRIORITY_COLORS[pr])}</div>
              <div><div class="mat">{ui.esc(r.material_desc)}</div><div class="code">{ui.esc(r.material_code)} · {ui.esc(r.category)}</div></div>
              <div><div class="k">Stock out</div><div class="v hot">{so} · {int(r.days_to_stockout)} d</div></div>
              <div><div class="k">Next PO</div><div class="v">{eta}</div></div>
              <div class="act">{ui.esc(r.action)}</div>
            </div>""")
        more = len(urgent) - 10
        st.markdown('<div class="feed">' + "".join(rows) + "</div>", unsafe_allow_html=True)
        if more > 0:
            st.caption(f"and {more} more in the Shortages tab")

    st.write("")
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        order = [p for p in PRIORITY_ORDER if p != "No demand"]
        d = shortage["priority"].astype(str).value_counts().reindex(order).fillna(0).reset_index()
        d.columns = ["priority", "materials"]
        fig = px.bar(d, x="materials", y="priority", orientation="h", color="priority",
                     color_discrete_map=ui.PRIORITY_COLORS, text="materials", title="Materials by priority")
        fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
        fig.update_layout(showlegend=False, xaxis_title=None, yaxis_title=None, xaxis_showgrid=False,
                          yaxis=dict(showgrid=False, categoryorder="array", categoryarray=order[::-1]),
                          xaxis_visible=False)
        chart(fig, 320)
    with c2:
        d = ageing.groupby("ageing_bucket", observed=False)["stock_value"].sum().reindex(AGEING_ORDER).fillna(0)
        d = d[d.index != "No expiry"].reset_index()
        d.columns = ["bucket", "value"]
        fig = px.bar(d, x="bucket", y="value", color="bucket", color_discrete_map=ui.AGEING_COLORS,
                     title="Stock value by shelf life left", text=d["value"].map(ui.money))
        fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
        fig.update_layout(showlegend=False, xaxis_title=None, yaxis_title=None, yaxis_visible=False)
        chart(fig, 320)

# --------------------------------------------------------------------------
# Shortages
# --------------------------------------------------------------------------
with tabs[1]:
    ui.section("Shortage tracker", f"{horizon} day projection")
    ui.hint("Usable stock plus open PO receipts minus requirement, projected day by day. "
            "Overdue POs are assumed to arrive today and are flagged for follow up.")
    f1, f2 = st.columns([2, 3])
    with f1:
        cats = category_filter("short_cat")
    with f2:
        pr = st.multiselect("Priority", PRIORITY_ORDER, default=["P1 Critical", "P2 High", "P3 Medium", "P4 PO dependent"])
    view = apply_cat(shortage, cats)
    view = view[view["priority"].isin(pr)] if pr else view
    view = view.assign(priority=flagged(view["priority"], PRIORITY_FLAG))
    req_cols = [c for c in shortage.columns if c.startswith("Req ")]
    order = (["priority", "material_desc", "stockout_date", "days_to_stockout", "action", "usable_stock",
              "shortage_qty", "next_po_eta", "open_po_qty", "overdue_po_qty", "order_by"] + req_cols +
             ["stockout_without_po", "qi_stock", "lead_time_days", "uom", "material_code", "category"])
    colcfg = {c: NUM(c.replace("Req ", "Req ")) for c in req_cols}
    colcfg.update({
        "priority": TEXT("Priority", "medium"), "material_desc": TEXT("Material", "medium"),
        "material_code": TEXT("Code"), "category": TEXT("Category"), "uom": TEXT("UoM"),
        "action": TEXT("Action", "large"), "usable_stock": NUM("Usable"), "qi_stock": NUM("of which QI"),
        "open_po_qty": NUM("Open PO"), "overdue_po_qty": NUM("Overdue PO"), "shortage_qty": NUM("Short by"),
        "next_po_eta": DATE("Next ETA"), "stockout_without_po": DATE("Stock out (no PO)"),
        "stockout_date": DATE("Stock out"), "order_by": DATE("Order by"),
        "days_to_stockout": NUM("Days left", "%d"), "lead_time_days": NUM("Lead time", "%d d"),
    })
    st.dataframe(view, hide_index=True, width="stretch", height=560, column_order=order, column_config=colcfg)
    st.caption(f"{len(view)} materials")

# --------------------------------------------------------------------------
# Cover vs TCS
# --------------------------------------------------------------------------
with tabs[2]:
    ui.section("Cover vs TCS", f"norm {tcs_days} days")
    cats = category_filter("tcs_cat")
    view = apply_cat(tcs, cats)
    view = view[view["status"] != "No demand"].sort_values("cover_days")
    within = (view["status"] == "Within TCS").mean() * 100 if len(view) else 0
    ui.stats_row([("Below TCS", str((view["status"] == "Below TCS").sum())),
                  ("Within TCS", str((view["status"] == "Within TCS").sum())),
                  ("Above TCS", str((view["status"] == "Above TCS").sum())),
                  ("Adherence", f"{within:.0f}%")])
    cap = tcs_days * 4
    upper = tcs_days * (1 + tol / 100)

    def cover_chart(df, title):
        df = df.assign(plot=df["cover_days"].clip(upper=cap))
        fig = px.bar(df, x="plot", y="material_desc", orientation="h", color="status",
                     color_discrete_map=ui.TCS_COLORS, title=title,
                     hover_data={"cover_days": ":.0f", "plot": False, "material_code": True, "status": False})
        fig.add_vline(x=tcs_days, line_dash="dash", line_color=ui.INK, line_width=1,
                      annotation_text=f"TCS {tcs_days}d", annotation_font_size=11)
        fig.add_vline(x=upper, line_dash="dot", line_color=ui.FAINT, line_width=1)
        fig.update_layout(yaxis=dict(title=None, categoryorder="array", categoryarray=df["material_desc"].tolist()[::-1],
                                     showgrid=False),
                          xaxis=dict(title="Days of cover", showgrid=True), showlegend=False)
        fig.update_traces(marker_line_width=0)
        return fig

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        chart(cover_chart(view.head(15), "Lowest cover · act first"), 520)
    with c2:
        chart(cover_chart(view.tail(15).iloc[::-1], "Highest cover · excess to review"), 520)

    tv = view.assign(status=flagged(view["status"], TCS_FLAG))
    st.dataframe(
        tv, hide_index=True, width="stretch", height=420,
        column_order=["status", "material_desc", "cover_days", "gap_days", "usable_stock", "avg_daily_req",
                      "stock_value", "category", "material_code"],
        column_config={
            "status": TEXT("Status"), "material_desc": TEXT("Material", "medium"), "material_code": TEXT("Code"),
            "category": TEXT("Category"),
            "cover_days": st.column_config.ProgressColumn("Cover (days)", format="%.0f", min_value=0, max_value=float(cap)),
            "gap_days": NUM("Gap vs TCS", "%+.0f"), "usable_stock": NUM("Usable"),
            "avg_daily_req": NUM("Daily req", "%.1f"), "stock_value": NUM("Value"),
        },
    )

# --------------------------------------------------------------------------
# Ageing
# --------------------------------------------------------------------------
with tabs[3]:
    ui.section("Ageing watch", "first expiry, first out")
    ui.hint("0 to 30 days left → raise QC revalidation. 1 to 3 months → prioritise in production. "
            "<b>At risk</b> is quantity that the requirement will not consume before the batch expires.")
    f1, f2, f3 = st.columns([2, 3, 1.4])
    with f1:
        cats = category_filter("age_cat")
    with f2:
        buckets = st.multiselect("Shelf life left", AGEING_ORDER, default=["Expired", "0 to 30 days", "1 to 3 months"])
    with f3:
        st.write("")
        only_risk = st.toggle("Only at risk", value=False)
    view = apply_cat(ageing, cats)
    view = view[view["ageing_bucket"].isin(buckets)] if buckets else view
    if only_risk:
        view = view[view["at_risk_qty"] > 0]
    ui.stats_row([("Batches", str(len(view))), ("Stock value", ui.money(view["stock_value"].sum())),
                  ("At risk value", ui.money(view["at_risk_value"].sum()))])

    runway = ageing[ageing["expiry_date"].notna() & (ageing["days_to_expiry"] <= 365)]
    if not runway.empty:
        fig = px.scatter(runway, x="expiry_date", y="stock_value", color="ageing_bucket",
                         size=runway["at_risk_value"].clip(lower=1) ** 0.5 + 4, size_max=26,
                         color_discrete_map=ui.AGEING_COLORS, title="Expiry runway · next 12 months",
                         hover_name="material_desc",
                         hover_data={"batch": True, "qty": ":.0f", "at_risk_value": ":,.0f", "ageing_bucket": False,
                                     "expiry_date": "|%d %b %Y", "stock_value": ":,.0f"},
                         category_orders={"ageing_bucket": AGEING_ORDER})
        fig.add_vline(x=pdate, line_color=ui.INK, line_width=1)
        fig.add_vrect(x0=pdate, x1=pdate + pd.Timedelta(days=30), fillcolor=ui.SIGNAL, opacity=0.06, line_width=0)
        fig.update_traces(marker=dict(line=dict(width=0), opacity=.85))
        fig.update_layout(xaxis_title=None, yaxis_title="Batch value", legend_title_text="")
        chart(fig, 380)

    av = view.assign(ageing_bucket=flagged(view["ageing_bucket"], AGEING_FLAG))
    st.dataframe(
        av, hide_index=True, width="stretch", height=460,
        column_order=["ageing_bucket", "material_desc", "batch", "days_to_expiry", "expiry_date", "action", "qty",
                      "at_risk_qty", "at_risk_value", "consumable_qty", "stock_value", "uom", "location",
                      "stock_type", "material_code", "category"],
        column_config={
            "ageing_bucket": TEXT("Shelf life left"), "material_desc": TEXT("Material", "medium"),
            "batch": TEXT("Batch"), "days_to_expiry": NUM("Days left", "%d"), "expiry_date": DATE("Expiry"),
            "action": TEXT("Action", "large"), "qty": NUM("Qty"), "at_risk_qty": NUM("At risk qty"),
            "at_risk_value": NUM("At risk value"), "consumable_qty": NUM("Consumable"),
            "stock_value": NUM("Value"), "uom": TEXT("UoM"), "location": TEXT("Location"),
            "stock_type": TEXT("Stock type"), "material_code": TEXT("Code"), "category": TEXT("Category"),
        },
    )

# --------------------------------------------------------------------------
# SLOB
# --------------------------------------------------------------------------
with tabs[4]:
    ui.section("Slow and obsolete", f"threshold {slob_days} days")
    ui.hint(f"<b>Non moving</b>: stock with no requirement in the next {horizon} days. "
            f"<b>Slow moving</b>: cover above {slob_days} days. Excess is stock beyond {slob_days} days of requirement.")
    cats = category_filter("slob_cat")
    view = apply_cat(slob, cats)
    view = view[view["slob_class"] != "Active"]
    ui.stats_row([("SLOB materials", str(len(view))), ("Excess value", ui.money(view["excess_value"].sum())),
                  ("Share of RM value", f"{view['excess_value'].sum() / max(summary['total_stock_value'], 1) * 100:.1f}%")])
    if not view.empty:
        c1, c2 = st.columns([1.6, 1], gap="medium")
        with c1:
            top = view.nlargest(12, "excess_value").sort_values("excess_value")
            fig = px.bar(top, x="excess_value", y="material_desc", color="slob_class", orientation="h",
                         color_discrete_map=ui.SLOB_COLORS, title="Largest excess positions",
                         text=top["excess_value"].map(ui.money))
            fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
            fig.update_layout(yaxis_title=None, xaxis_visible=False, yaxis_showgrid=False, legend_title_text="")
            chart(fig, 440)
        with c2:
            cat = view.groupby("category")["excess_value"].sum().sort_values(ascending=False).reset_index()
            fig = go.Figure(go.Pie(labels=cat["category"], values=cat["excess_value"], hole=.62, sort=False,
                                   marker=dict(colors=[ui.INK, ui.SIGNAL, ui.AMBER, ui.STEEL, ui.SAGE, ui.OCHRE, ui.CLAY]),
                                   textinfo="percent", textfont=dict(color="#fff", size=11)))
            fig.update_layout(title="Excess by category", showlegend=True,
                              annotations=[dict(text=ui.money(cat["excess_value"].sum()), showarrow=False,
                                                font=dict(family="Instrument Serif, serif", size=30, color=ui.INK))])
            chart(fig, 440)
    sv = view.assign(slob_class=flagged(view["slob_class"], SLOB_FLAG))
    st.dataframe(
        sv, hide_index=True, width="stretch",
        column_order=["slob_class", "material_desc", "excess_value", "excess_qty", "cover_days", "usable_stock",
                      "horizon_req", "stock_value", "unit_cost", "category", "material_code"],
        column_config={
            "slob_class": TEXT("Class"), "material_desc": TEXT("Material", "medium"), "material_code": TEXT("Code"),
            "category": TEXT("Category"), "usable_stock": NUM("Usable"), "horizon_req": NUM("Req in horizon"),
            "cover_days": NUM("Cover (days)"), "excess_qty": NUM("Excess qty"), "unit_cost": NUM("Unit cost", "%.2f"),
            "stock_value": NUM("Stock value"), "excess_value": NUM("Excess value"),
        },
    )

# --------------------------------------------------------------------------
# Material
# --------------------------------------------------------------------------
with tabs[5]:
    options = (shortage["material_code"] + " · " + shortage["material_desc"]).tolist()
    pick = st.selectbox("Material", options, label_visibility="collapsed")
    code = pick.split(" · ")[0]
    row = shortage[shortage["material_code"] == code].iloc[0]
    pr = str(row["priority"])
    st.markdown(f'<div style="margin:18px 0 6px">{ui.pill(pr, ui.PRIORITY_COLORS[pr])}</div>'
                f'<div class="headline" style="font-size:52px;max-width:none;margin:6px 0 4px">{ui.esc(row["material_desc"])}</div>'
                f'<div class="subline" style="margin-bottom:18px">{ui.esc(code)} · {ui.esc(row["category"])} · '
                f'lead time {int(row["lead_time_days"])} days</div>', unsafe_allow_html=True)
    so = row["stockout_date"].strftime("%d %b %Y") if pd.notna(row["stockout_date"]) else "Not in window"
    ui.stats_row([("Usable stock", f"{row['usable_stock']:,.0f} {row['uom']}"),
                  ("Req in horizon", f"{row['horizon_req']:,.0f}"),
                  ("Open PO", f"{row['open_po_qty']:,.0f}"),
                  ("Stock out", so)], small=True)
    if row["action"]:
        ui.hint(f"<b>Next step</b> · {ui.esc(row['action'])}")

    p = proj[proj["material_code"] == code]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=p["date"], y=p["balance_without_po"], name="Without PO",
                             line=dict(color=ui.FAINT, dash="dot", width=1.5)))
    fig.add_trace(go.Scatter(x=p["date"], y=p["balance"].clip(lower=0), name="Projected stock",
                             line=dict(color=ui.INK, width=2.5), fill="tozeroy", fillcolor="rgba(20,20,20,.06)"))
    neg = p["balance"].clip(upper=0)
    if (neg < 0).any():
        fig.add_trace(go.Scatter(x=p["date"], y=neg, name="Shortfall", line=dict(color=ui.SIGNAL, width=2),
                                 fill="tozeroy", fillcolor="rgba(232,65,44,.12)"))
    rec = p[p["receipts"] > 0]
    if not rec.empty:
        fig.add_trace(go.Bar(x=rec["date"], y=rec["receipts"], name="PO receipt", marker_color=ui.STEEL, opacity=.6,
                             width=86400000 * 1.2))
    fig.add_hline(y=0, line_color=ui.INK, line_width=1)
    fig.update_layout(title="Stock projection", yaxis_title=row["uom"], hovermode="x unified")
    chart(fig, 420)

    b = ageing[ageing["material_code"] == code].assign(ageing_bucket=lambda d: flagged(d["ageing_bucket"], AGEING_FLAG))
    st.dataframe(b, hide_index=True, width="stretch",
                 column_order=["ageing_bucket", "batch", "location", "stock_type", "qty", "expiry_date",
                               "days_to_expiry", "at_risk_qty", "action"],
                 column_config={"ageing_bucket": TEXT("Shelf life left"), "batch": TEXT("Batch"),
                                "location": TEXT("Location"), "stock_type": TEXT("Stock type"), "qty": NUM("Qty"),
                                "expiry_date": DATE("Expiry"), "days_to_expiry": NUM("Days left", "%d"),
                                "at_risk_qty": NUM("At risk"), "action": TEXT("Action", "large")})

# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
with tabs[6]:
    ui.section("Export", "one workbook")
    ui.hint("Every table in this analysis (summary, shortages, cover, ageing, SLOB) in one Excel file, "
            "ready to circulate as the daily RM update.")
    st.download_button("Download RM analysis  ↓", data=to_excel(results),
                       file_name=f"RM_analysis_{pdate:%Y%m%d}.xlsx", type="primary",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

st.markdown(f'<div class="foot"><span>RM Planning Analyzer</span><span>Snapshot {pdate:%d %b %Y} · '
            f'{int(summary["materials"])} materials</span></div>', unsafe_allow_html=True)
