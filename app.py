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
from analysis import (AGEING_ORDER, OPTIONAL_SHEETS, SHEETS, STATUS_ORDER, Settings, analyze, load_workbook,
                      to_excel, validate)
from sample_data import make_sample, to_workbook

st.set_page_config(page_title="RM Planning Analyzer", page_icon="◐", layout="wide")
ui.inject_css()

STATUS_FLAG = {"Not covered": "🔴", "PO arrives late": "🟠", "Covered only if PR converted": "🟡",
               "Covered with PO": "🔵", "Covered by stock": "🟢", "No requirement": "⚪"}
AGEING_FLAG = {"Expired": "🟤", "Revalidate": "🔴", "Prioritise": "🟠", "Up to 6 months": "🟡",
               "Above 6 months": "🟢", "No expiry": "⚪"}
TCS_FLAG = {"Below TCS": "🔴", "Within TCS": "🟢", "Above TCS": "🔵", "No demand": "⚪"}
SLOB_FLAG = {"Non moving": "🟤", "Slow moving": "🟠"}
CHECK_FLAG = {"Late": "🔴", "On time": "🟢", "Early": "🔵", "Not needed in plan": "⚪", "Overdue": "🟠"}


def NUM(label, fmt="%.0f"):
    return st.column_config.NumberColumn(label, format=fmt)


def DATE(label):
    return st.column_config.DateColumn(label, format="DD MMM YY")


def TEXT(label, width=None):
    return st.column_config.TextColumn(label, width=width)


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
    return series.astype(str).map(lambda v: f"{flags.get(v, '')} {v}".strip())


def check_kind(s: pd.Series) -> pd.Series:
    return s.astype(str).str.extract(r"^(Late|On time|Early|Not needed in plan)", expand=False).fillna("On time")


def fdate(x, fmt="%d %b") -> str:
    return pd.Timestamp(x).strftime(fmt) if pd.notna(x) else "None"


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
    c1, c2 = st.columns(2)
    tcs_days = c1.number_input("TCS (days)", 5, 365, 45, step=5)
    tol = c2.number_input("Band ± %", 0, 100, 20, step=5, help="Within TCS = cover inside TCS ± this %.")
    c1, c2 = st.columns(2)
    reval = c1.number_input("Revalidate ≤ d", 5, 120, 30, step=5, help="Shelf life left for a QC revalidation request.")
    prio = c2.number_input("Prioritise ≤ d", 10, 365, 90, step=10, help="Shelf life left to prioritise in production.")
    c1, c2 = st.columns(2)
    slob_days = c1.number_input("SLOB > d", 60, 730, 180, step=30, help="Cover above this counts as slow moving.")
    default_lt = c2.number_input("Default LT", 5, 180, 30, step=5,
                                 help="Lead time when there is no override and no PO history.")
    excl_exp = st.toggle("Exclude expired batches from usable stock", value=False)

    st.markdown('<div class="side-label">Reference</div>', unsafe_allow_html=True)
    with st.expander("Workbook format"):
        st.markdown("**Required**")
        for sheet, cols in SHEETS.items():
            st.markdown(f"`{sheet}`: " + ", ".join(cols))
        st.markdown("**Optional**")
        for sheet, cols in OPTIONAL_SHEETS.items():
            st.markdown(f"`{sheet}`: " + ", ".join(cols))
        st.caption("Optional columns: lead_time_days on materials (your override), order_date and revised_eta on "
                   "open_po. Blocked stock is not usable; QI is.")
    with st.expander("How lead time is chosen"):
        st.caption("1. Your override on the materials sheet. 2. Average of order date to ETA across the RM's POs. "
                   "3. The default lead time above.")

if source == "Upload my workbook" and uploaded is None:
    st.markdown('<div class="eyebrow"><span class="dot"></span>Waiting for data</div>'
                '<div class="headline">Drop in your <em>workbook</em> to begin.</div>'
                '<div class="subline">Use <b>Download template</b> in the sidebar for the exact layout: four required '
                'sheets (materials, stock, requirements, open POs) and four optional ones (PRs, transitions, NPD).</div>',
                unsafe_allow_html=True)
    st.stop()

file_bytes = uploaded.getvalue() if uploaded is not None else sample_bytes(planning_date)
cfg = Settings(planning_date=pd.Timestamp(planning_date), tcs_days=int(tcs_days), tcs_tolerance_pct=int(tol),
               slob_cover_days=int(slob_days), reval_days=int(reval), prioritise_days=int(max(prio, reval + 1)),
               default_lead_time=int(default_lt), exclude_expired=excl_exp)
results, errors = run(file_bytes, cfg)
if errors:
    st.error("The workbook could not be read:\n\n" + "\n".join(f"* {e}" for e in errors))
    st.stop()

S = results["summary"].iloc[0]
cov, monthly, po_check, pr_plan = (results[k] for k in ["coverage", "monthly", "po_check", "pr_plan"])
tcs, ageing, slob, proj = (results[k] for k in ["tcs", "ageing", "slob", "projection"])
pdate = pd.Timestamp(planning_date)
plan_end = pd.Timestamp(S["plan_end"])

# --------------------------------------------------------------------------
# Hero
# --------------------------------------------------------------------------
not_cov = int(S["status: Not covered"])
late = int(S["status: PO arrives late"])
if not_cov:
    headline = f'<em>{not_cov}</em> RM{"s are" if not_cov > 1 else " is"} not covered for the plan.'
elif late:
    headline = f'<em>{late}</em> RM{"s" if late > 1 else ""} wait on a PO that lands too late.'
else:
    headline = "Every RM is covered. <em>Good day.</em>"
src_badge = "Sample data · fictional" if source == "Sample data" else (uploaded.name if uploaded else "")
st.markdown(f"""
<div class="hero">
  <div>
    <div class="eyebrow"><span class="dot"></span>RM planning brief · {pdate:%d %b %Y} to {plan_end:%b %Y}</div>
    <div class="headline">{headline}</div>
    <div class="subline"><b>{int(S['inside_lead_time'])}</b> run out inside their lead time ·
      <b>{int(S['po_late'])}</b> PO lines land after they are needed · <b>{int(S['pr_convert_now'])}</b> PRs to convert now ·
      TCS adherence <b>{S['tcs_adherence_pct']:.0f}%</b></div>
  </div>
  <div class="badge">{ui.esc(src_badge)}</div>
</div>
""", unsafe_allow_html=True)

sc = cov["status"].astype(str).value_counts()
tc = tcs["status"].value_counts()
ab = ageing.groupby("band", observed=False)["stock_value"].sum()
slob_share = S["slob_value"] / max(S["total_stock_value"], 1) * 100
nm = slob.loc[slob["slob_class"] == "Non moving", "excess_value"].sum()
sm = slob.loc[slob["slob_class"] == "Slow moving", "excess_value"].sum()
ck = check_kind(po_check["check"]).value_counts() if len(po_check) else pd.Series(dtype=int)

st.markdown(f"""
<div class="bento">
  <div class="card dark">
    <div class="label">RM stock value</div>
    <div class="value">{ui.money(S['total_stock_value'])}</div>
    {ui.segbar([(b, ab.get(b, 0), ui.AGEING_COLORS[b]) for b in AGEING_ORDER if b != "No expiry"])}
  </div>
  <div class="card">
    <div class="label">Coverage</div>
    <div class="value">{not_cov + late}<small>at risk</small></div>
    {ui.segbar([(s, sc.get(s, 0), ui.STATUS_COLORS[s]) for s in STATUS_ORDER[:5]], legend=False)}
    <div class="note">{sc.get('Covered by stock', 0) + sc.get('Covered with PO', 0)} of {int(S['materials'])} RMs covered · {int(S['plan_months'])} month plan</div>
  </div>
  <div class="card">
    <div class="label">PO delivery</div>
    <div class="value">{int(S['po_late'])}<small>late</small></div>
    {ui.segbar([(k, ck.get(k, 0), ui.CHECK_COLORS[k]) for k in ["Late", "On time", "Early", "Not needed in plan"]], legend=False)}
    <div class="note">{int(S['po_lines'])} open lines · {int(S['po_overdue'])} overdue</div>
  </div>
  <div class="card">
    <div class="label">TCS adherence</div>
    <div class="value">{S['tcs_adherence_pct']:.0f}<small>%</small></div>
    {ui.segbar([(s, tc.get(s, 0), ui.TCS_COLORS[s]) for s in ["Below TCS", "Within TCS", "Above TCS"]], legend=False)}
    <div class="note">{tc.get('Below TCS', 0)} below · {tc.get('Above TCS', 0)} above</div>
  </div>
  <div class="card">
    <div class="label">Near expiry</div>
    <div class="value">{ui.money(S['near_expiry_value'])}</div>
    <div class="note">within {int(cfg.prioritise_days)} days · <b>{ui.money(S['expired_value'])}</b> expired</div>
  </div>
  <div class="card">
    <div class="label">SLOB excess</div>
    <div class="value">{ui.money(S['slob_value'])}</div>
    {ui.segbar([("Non moving", nm, ui.SLOB_COLORS["Non moving"]), ("Slow moving", sm, ui.SLOB_COLORS["Slow moving"])], legend=False)}
    <div class="note">{slob_share:.1f}% of RM value</div>
  </div>
</div>
""", unsafe_allow_html=True)

tabs = st.tabs(["Today", "Coverage", "Orders", "Cover vs TCS", "Ageing", "SLOB", "Transitions & NPD", "Material", "Export"])
categories = sorted(cov["category"].unique())


def category_filter(key: str):
    return st.multiselect("Category", categories, default=[], placeholder="All categories", key=key)


def apply_cat(df: pd.DataFrame, cats):
    return df[df["category"].isin(cats)] if cats else df


# --------------------------------------------------------------------------
# Today
# --------------------------------------------------------------------------
with tabs[0]:
    urgent = cov[cov["status"].isin(["Not covered", "PO arrives late"])].sort_values("stockout_date", na_position="last")
    ui.section("Act today", f"{len(urgent)} RMs · not covered or PO late")
    if urgent.empty:
        st.markdown('<div class="empty">Nothing urgent. Every RM is covered by stock or POs that land in time.</div>',
                    unsafe_allow_html=True)
    else:
        items = []
        for r in urgent.head(10).itertuples():
            stt = str(r.status)
            so = f"{fdate(r.stockout_date)} · {int(r.days_to_stockout)} d" if pd.notna(r.stockout_date) else "Beyond plan"
            hot = " hot" if r.inside_lead_time else ""
            items.append(f"""
            <div class="item">
              <div>{ui.pill(stt, ui.STATUS_COLORS[stt])}</div>
              <div><div class="mat">{ui.esc(r.material_desc)}</div><div class="code">{ui.esc(r.material_code)} · {ui.esc(r.category)}</div></div>
              <div><div class="k">Stock out</div><div class="v{hot}">{so}</div></div>
              <div><div class="k">Lead time</div><div class="v">{int(r.lead_time)} d <span class="code">{ui.esc(r.lt_source)}</span></div></div>
              <div class="act">{ui.esc(r.action)}</div>
            </div>""")
        st.markdown('<div class="feed">' + "".join(items) + "</div>", unsafe_allow_html=True)
        if len(urgent) > 10:
            st.caption(f"and {len(urgent) - 10} more in the Coverage tab")

    st.write("")
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        d = cov["status"].astype(str).value_counts().reindex(STATUS_ORDER).fillna(0).reset_index()
        d.columns = ["status", "rms"]
        fig = px.bar(d, x="rms", y="status", orientation="h", color="status", text="rms",
                     color_discrete_map=ui.STATUS_COLORS, title="RMs by coverage status")
        fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
        fig.update_layout(showlegend=False, xaxis_visible=False, yaxis_title=None,
                          yaxis=dict(showgrid=False, categoryorder="array", categoryarray=STATUS_ORDER[::-1]))
        chart(fig, 330)
    with c2:
        if len(monthly):
            b = monthly[monthly["buy_qty"] > 0].assign(when=lambda x: x["order_now"].map({True: "Order now", False: "Order later"}))
            months_order = list(dict.fromkeys(monthly["month"]))
            d = b.groupby(["month", "when"]).size().reset_index(name="rms")
            fig = px.bar(d, x="month", y="rms", color="when", title="RMs to buy, by month of need",
                         color_discrete_map={"Order now": ui.SIGNAL, "Order later": ui.INK},
                         category_orders={"month": months_order}, text="rms")
            fig.update_traces(marker_line_width=0, textposition="inside")
            fig.update_layout(xaxis_title=None, yaxis_visible=False, legend_title_text="")
            chart(fig, 330)

# --------------------------------------------------------------------------
# Coverage
# --------------------------------------------------------------------------
with tabs[1]:
    ui.section("RM coverage", f"plan to {plan_end:%d %b %Y}")
    ui.hint("Covered till = the last day stock (and POs, and PRs) meets the RPP. Status checks quantity first, "
            "then timing: <b>PO arrives late</b> means the quantity is there but a PO lands after stock runs out. "
            "Month 1 counts only the days left from the planning date.")
    f1, f2 = st.columns([2, 3])
    with f1:
        cats = category_filter("cov_cat")
    with f2:
        stf = st.multiselect("Status", STATUS_ORDER, default=STATUS_ORDER[:4])
    view = apply_cat(cov, cats)
    view = view[view["status"].isin(stf)] if stf else view
    view = view.assign(
        status=flagged(view["status"], STATUS_FLAG),
        covered_till_po=view["covered_till_po"].map(lambda d: fdate(d, "%d %b %y") if pd.notna(d) else "Whole plan"),
        stockout_date=view["stockout_date"].map(lambda d: fdate(d, "%d %b %y") if pd.notna(d) else "No stock out"))
    req_cols = [c for c in cov.columns if c.startswith("Req ")]
    order = (["status", "material_desc", "covered_till_po", "stockout_date", "days_to_stockout", "action",
              "usable_stock", "total_req", "open_po", "open_pr", "short_after_po", "in_open_pr", "extra_to_raise",
              "lead_time", "lt_source", "order_by", "covered_till_stock", "covered_till_all", "next_po_eta",
              "overdue_po"] + req_cols + ["qi_stock", "blocked_stock", "expiring_in_plan", "uom", "material_code", "category"])
    colcfg = {c: NUM(c) for c in req_cols}
    colcfg.update({
        "status": TEXT("Status", "medium"), "material_desc": TEXT("Material", "medium"), "action": TEXT("Action", "large"),
        "covered_till_po": TEXT("Covered till (qty)"), "stockout_date": TEXT("Stock out (by ETA)"),
        "days_to_stockout": NUM("Days left", "%d"), "usable_stock": NUM("Usable"), "total_req": NUM("Plan req"),
        "open_po": NUM("Open PO"), "open_pr": NUM("Open PR"), "short_after_po": NUM("Short after PO"),
        "in_open_pr": NUM("of which in PR"), "extra_to_raise": NUM("Extra to raise"), "lead_time": NUM("LT", "%d d"),
        "lt_source": TEXT("LT source"), "order_by": DATE("Order by"), "covered_till_stock": DATE("Covered till: stock"),
        "covered_till_all": DATE("Covered till: + PR"), "next_po_eta": DATE("Next PO"), "overdue_po": NUM("Overdue PO"),
        "qi_stock": NUM("of which QI"), "blocked_stock": NUM("Blocked"), "expiring_in_plan": NUM("Expiring in plan"),
        "uom": TEXT("UoM"), "material_code": TEXT("Code"), "category": TEXT("Category"),
    })
    st.dataframe(view, hide_index=True, width="stretch", height=560, column_order=order, column_config=colcfg)
    st.caption(f"{len(view)} RMs")

# --------------------------------------------------------------------------
# Orders
# --------------------------------------------------------------------------
with tabs[2]:
    ui.section("Orders", "buy plan · PO check · PR conversion")
    ui.stats_row([("Month lines to order now", str(int(S["order_now_lines"]))),
                  ("PO lines late", str(int(S["po_late"]))), ("PO lines overdue", str(int(S["po_overdue"]))),
                  ("PRs to convert now", str(int(S["pr_convert_now"])))])
    sub = st.tabs(["Monthly buy plan", "PO delivery check", "PR conversion"])

    with sub[0]:
        ui.hint("Month by month: opening stock plus PO arrivals by ETA, less the RPP. What is still short after open "
                "PRs is the quantity to buy that month, ordered one lead time before the month starts.")
        if monthly.empty:
            st.info("No requirement in the plan.")
        else:
            months_order = list(dict.fromkeys(monthly["month"]))
            buy = monthly[monthly["buy_qty"] > 0]
            wide = buy.pivot_table(index=["material_code", "material_desc", "category"], columns="month",
                                   values="buy_qty", aggfunc="sum").reindex(columns=months_order)
            first = buy.sort_values("month_start").groupby("material_code").agg(
                first_month=("month", "first"), earliest_order_by=("order_by", "min"), order_now=("order_now", "any"))
            wide = wide.reset_index().merge(first, on="material_code")
            wide[months_order] = wide[months_order].fillna(0)
            wide["total_to_buy"] = wide[months_order].sum(axis=1)
            wide["when"] = wide["order_now"].map({True: "🔴 Order now", False: "⚫ Order later"})
            wide = wide.sort_values(["order_now", "earliest_order_by"], ascending=[False, True])
            cats = category_filter("buy_cat")
            wv = apply_cat(wide, cats)
            st.dataframe(
                wv, hide_index=True, width="stretch", height=440,
                column_order=["when", "material_desc", "earliest_order_by", "first_month", "total_to_buy"] + months_order
                + ["category", "material_code"],
                column_config={"when": TEXT("When"), "material_desc": TEXT("Material", "medium"),
                               "earliest_order_by": DATE("Order by"), "first_month": TEXT("First month"),
                               "total_to_buy": NUM("Total to buy"), "category": TEXT("Category"),
                               "material_code": TEXT("Code"), **{m: NUM(m) for m in months_order}})
            st.caption(f"{len(wv)} RMs need buying beyond open POs and PRs")

    with sub[1]:
        ui.hint("Each PO line against the day stock plus earlier arrivals run out. Revised ETAs override the PO date; "
                f"overdue POs are assumed to land today. More than {cfg.early_po_days} days early counts as early.")
        if po_check.empty:
            st.info("No open POs.")
        else:
            pc = po_check.assign(kind=check_kind(po_check["check"]))
            pc["gap_days"] = (pc["eta_used"] - pc["needed_by"]).dt.days
            g = pc.dropna(subset=["gap_days"])
            if len(g):
                fig = px.strip(g, x="gap_days", y="kind", color="kind", color_discrete_map=ui.CHECK_COLORS,
                               hover_name="material_desc", hover_data={"po_number": True, "qty": ":,.0f", "kind": False},
                               title="Delivery gap · days between ETA and need (right of zero = late)")
                fig.add_vline(x=0, line_color=ui.INK, line_width=1)
                fig.update_traces(marker=dict(size=11, opacity=.85, line=dict(width=0)))
                fig.update_layout(showlegend=False, yaxis_title=None, xaxis_title="Days")
                chart(fig, 280)
            pv = pc.assign(check=pc.apply(lambda r: f"{CHECK_FLAG['Overdue'] if r['overdue'] else CHECK_FLAG.get(r['kind'], '')} "
                                          f"{'Overdue, confirm ETA · ' if r['overdue'] else ''}{r['check']}", axis=1))
            pv["rank"] = pv["kind"].map({"Late": 0, "On time": 1, "Early": 2, "Not needed in plan": 3}) - pv["overdue"] * 0.5
            pv = pv.sort_values(["rank", "gap_days"], ascending=[True, False])
            st.dataframe(pv, hide_index=True, width="stretch", height=420,
                         column_order=["check", "material_desc", "po_number", "qty", "eta_used", "needed_by", "po_date",
                                       "revised_eta", "supplier", "material_code"],
                         column_config={"check": TEXT("Check", "large"), "material_desc": TEXT("Material", "medium"),
                                        "po_number": TEXT("PO"), "qty": NUM("Qty"), "eta_used": DATE("ETA used"),
                                        "needed_by": DATE("Needed by"), "po_date": DATE("PO date"),
                                        "revised_eta": DATE("Revised ETA"), "supplier": TEXT("Supplier"),
                                        "material_code": TEXT("Code")})

    with sub[2]:
        ui.hint("Needed by = the day stock plus all open POs plus earlier PRs of the same RM run out. "
                "Convert by = needed by less lead time. Expected delivery = later of today and release date, plus lead time.")
        if pr_plan.empty:
            st.info("No open PRs in the workbook.")
        else:
            prv = pr_plan.assign(action=pr_plan["action"].map(
                lambda a: ("🔴 " if a == "Convert now" else "⚪ " if a.startswith("Not needed") else "⚫ ") + a))
            prv = prv.sort_values("convert_by", na_position="last")
            st.dataframe(prv, hide_index=True, width="stretch",
                         column_order=["action", "material_desc", "pr_number", "qty", "convert_by", "needed_by",
                                       "expected_delivery", "check", "release_date", "lead_time", "material_code"],
                         column_config={"action": TEXT("Action", "medium"), "material_desc": TEXT("Material", "medium"),
                                        "pr_number": TEXT("PR"), "qty": NUM("Qty"), "convert_by": DATE("Convert by"),
                                        "needed_by": DATE("Needed by"), "expected_delivery": DATE("Expected delivery"),
                                        "check": TEXT("Delivery check", "large"), "release_date": DATE("Released"),
                                        "lead_time": NUM("LT", "%d d"), "material_code": TEXT("Code")})

# --------------------------------------------------------------------------
# Cover vs TCS
# --------------------------------------------------------------------------
with tabs[3]:
    ui.section("Cover vs TCS", f"norm {tcs_days} days ± {tol}%")
    ui.hint("Cover = usable stock ÷ average daily RPP over the plan. Within TCS = cover between "
            f"{tcs_days * (1 - tol / 100):.0f} and {tcs_days * (1 + tol / 100):.0f} days.")
    cats = category_filter("tcs_cat")
    view = apply_cat(tcs, cats)
    view = view[view["status"] != "No demand"].sort_values("cover_days")
    ui.stats_row([("Below TCS", str((view["status"] == "Below TCS").sum())),
                  ("Within TCS", str((view["status"] == "Within TCS").sum())),
                  ("Above TCS", str((view["status"] == "Above TCS").sum())),
                  ("Qty to reach TCS", ui.money(view["qty_to_reach_tcs"].sum()))])
    cap, lo, hi = tcs_days * 4, tcs_days * (1 - tol / 100), tcs_days * (1 + tol / 100)

    def cover_chart(df, title):
        df = df.assign(plot=df["cover_days"].clip(upper=cap))
        fig = px.bar(df, x="plot", y="material_desc", orientation="h", color="status", color_discrete_map=ui.TCS_COLORS,
                     title=title, hover_data={"cover_days": ":.0f", "plot": False, "material_code": True, "status": False})
        fig.add_vrect(x0=lo, x1=hi, fillcolor=ui.SAGE, opacity=.08, line_width=0)
        fig.add_vline(x=tcs_days, line_dash="dash", line_color=ui.INK, line_width=1,
                      annotation_text=f"TCS {tcs_days}d", annotation_font_size=11)
        fig.update_layout(yaxis=dict(title=None, categoryorder="array", categoryarray=df["material_desc"].tolist()[::-1],
                                     showgrid=False), xaxis=dict(title="Days of cover"), showlegend=False)
        fig.update_traces(marker_line_width=0)
        return fig

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        chart(cover_chart(view.head(15), "Lowest cover · act first"), 520)
    with c2:
        chart(cover_chart(view.tail(15).iloc[::-1], "Highest cover · excess to review"), 520)
    st.dataframe(
        view.assign(status=flagged(view["status"], TCS_FLAG)), hide_index=True, width="stretch", height=420,
        column_order=["status", "material_desc", "cover_days", "cover_days_with_po", "gap_days", "qty_to_reach_tcs",
                      "qty_above_band", "usable_stock", "avg_daily_req", "stock_value", "category", "material_code"],
        column_config={
            "status": TEXT("Status"), "material_desc": TEXT("Material", "medium"), "material_code": TEXT("Code"),
            "category": TEXT("Category"),
            "cover_days": st.column_config.ProgressColumn("Cover (days)", format="%.0f", min_value=0, max_value=float(cap)),
            "cover_days_with_po": NUM("Cover with PO"), "gap_days": NUM("Gap vs TCS", "%+.0f"),
            "qty_to_reach_tcs": NUM("Qty to reach TCS"), "qty_above_band": NUM("Qty above band"),
            "usable_stock": NUM("Usable"), "avg_daily_req": NUM("Daily req", "%.1f"), "stock_value": NUM("Value"),
        })

# --------------------------------------------------------------------------
# Ageing
# --------------------------------------------------------------------------
with tabs[4]:
    ui.section("Ageing watch", "first expiry, first out")
    ui.hint(f"<b>Revalidate</b>: 0 to {cfg.reval_days} days of shelf life left, raise a QC revalidation request. "
            f"<b>Prioritise</b>: up to {cfg.prioritise_days} days, push into production. "
            "<b>At risk</b> is quantity the plan will not consume before the batch expires.")
    f1, f2, f3 = st.columns([2, 3, 1.4])
    with f1:
        cats = category_filter("age_cat")
    with f2:
        bands = st.multiselect("Shelf life", AGEING_ORDER, default=["Expired", "Revalidate", "Prioritise"])
    with f3:
        st.write("")
        only_risk = st.toggle("Only at risk", value=False)
    view = apply_cat(ageing, cats)
    view = view[view["band"].isin(bands)] if bands else view
    if only_risk:
        view = view[view["at_risk_qty"] > 0]
    ui.stats_row([("Batches", str(len(view))), ("Stock value", ui.money(view["stock_value"].sum())),
                  ("At risk value", ui.money(view["at_risk_value"].sum()))])
    runway = ageing[ageing["expiry_date"].notna() & (ageing["days_to_expiry"] <= 365)]
    if not runway.empty:
        fig = px.scatter(runway, x="expiry_date", y="stock_value", color="band",
                         size=runway["at_risk_value"].clip(lower=1) ** 0.5 + 4, size_max=26,
                         color_discrete_map=ui.AGEING_COLORS, title="Expiry runway · next 12 months",
                         hover_name="material_desc", category_orders={"band": AGEING_ORDER},
                         hover_data={"batch": True, "qty": ":.0f", "at_risk_value": ":,.0f", "band": False,
                                     "expiry_date": "|%d %b %Y", "stock_value": ":,.0f"})
        fig.add_vline(x=pdate, line_color=ui.INK, line_width=1)
        fig.add_vrect(x0=pdate, x1=pdate + pd.Timedelta(days=cfg.reval_days), fillcolor=ui.SIGNAL, opacity=.07, line_width=0)
        fig.add_vrect(x0=pdate + pd.Timedelta(days=cfg.reval_days), x1=pdate + pd.Timedelta(days=cfg.prioritise_days),
                      fillcolor=ui.AMBER, opacity=.06, line_width=0)
        fig.update_traces(marker=dict(line=dict(width=0), opacity=.85))
        fig.update_layout(xaxis_title=None, yaxis_title="Batch value", legend_title_text="")
        chart(fig, 380)
    st.dataframe(
        view.assign(band=flagged(view["band"], AGEING_FLAG)), hide_index=True, width="stretch", height=460,
        column_order=["band", "material_desc", "batch", "days_to_expiry", "expiry_date", "action", "qty", "at_risk_qty",
                      "at_risk_value", "consumable_qty", "stock_value", "uom", "location", "stock_type",
                      "material_code", "category"],
        column_config={
            "band": TEXT("Shelf life"), "material_desc": TEXT("Material", "medium"), "batch": TEXT("Batch"),
            "days_to_expiry": NUM("Days left", "%d"), "expiry_date": DATE("Expiry"), "action": TEXT("Action", "large"),
            "qty": NUM("Qty"), "at_risk_qty": NUM("At risk qty"), "at_risk_value": NUM("At risk value"),
            "consumable_qty": NUM("Used in time"), "stock_value": NUM("Value"), "uom": TEXT("UoM"),
            "location": TEXT("Location"), "stock_type": TEXT("Stock type"), "material_code": TEXT("Code"),
            "category": TEXT("Category"),
        })

# --------------------------------------------------------------------------
# SLOB
# --------------------------------------------------------------------------
with tabs[5]:
    ui.section("Slow and obsolete", f"threshold {slob_days} days")
    ui.hint(f"<b>Non moving</b>: stock with no RPP in the plan. <b>Slow moving</b>: cover above {slob_days} days. "
            f"Excess is stock beyond {slob_days} days of requirement.")
    cats = category_filter("slob_cat")
    view = apply_cat(slob, cats)
    view = view[view["slob_class"] != "Active"]
    ui.stats_row([("SLOB RMs", str(len(view))), ("Excess value", ui.money(view["excess_value"].sum())),
                  ("Share of RM value", f"{view['excess_value'].sum() / max(S['total_stock_value'], 1) * 100:.1f}%")])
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
            fig.update_layout(title="Excess by category",
                              annotations=[dict(text=ui.money(cat["excess_value"].sum()), showarrow=False,
                                                font=dict(family="Instrument Serif, serif", size=30, color=ui.INK))])
            chart(fig, 440)
    st.dataframe(
        view.assign(slob_class=flagged(view["slob_class"], SLOB_FLAG)), hide_index=True, width="stretch",
        column_order=["slob_class", "material_desc", "excess_value", "excess_qty", "cover_days", "usable_stock",
                      "total_req", "stock_value", "unit_cost", "category", "material_code"],
        column_config={
            "slob_class": TEXT("Class"), "material_desc": TEXT("Material", "medium"), "material_code": TEXT("Code"),
            "category": TEXT("Category"), "usable_stock": NUM("Usable"), "total_req": NUM("Plan req"),
            "cover_days": NUM("Cover (days)"), "excess_qty": NUM("Excess qty"), "unit_cost": NUM("Unit cost", "%.2f"),
            "stock_value": NUM("Stock value"), "excess_value": NUM("Excess value"),
        })

# --------------------------------------------------------------------------
# Transitions & NPD
# --------------------------------------------------------------------------
with tabs[6]:
    trans, npd_plan, npd_lines = results["transitions"], results["npd_plan"], results["npd_lines"]
    ui.section("RM transitions", f"{len(trans)} switches")
    ui.hint("Old RM requirement before the switch date stays on the old code; the rest moves to the new code "
            "(× ratio). The old side shows what to buy, cut or use up; the new side what to order and by when.")
    if trans.empty:
        st.info("Add a transitions sheet to plan old to new RM switches.")
    else:
        cards = []
        for r in trans.itertuples():
            cards.append(f"""
            <div class="item" style="grid-template-columns: 1.3fr 1.3fr .8fr 1.6fr 1.6fr">
              <div><div class="k">Old RM</div><div class="mat">{ui.esc(r.old_desc)}</div><div class="code">{ui.esc(r.old_material)}</div></div>
              <div><div class="k">New RM</div><div class="mat">{ui.esc(r.new_desc)}</div><div class="code">{ui.esc(r.new_material)} · ratio {r.ratio:g}</div></div>
              <div><div class="k">Switch</div><div class="v">{fdate(r.switch_date, '%d %b %Y')}</div></div>
              <div><div class="k">Old RM</div><div class="act">{ui.esc(r.old_action)}</div></div>
              <div><div class="k">New RM</div><div class="act">{ui.esc(r.new_action)}{f" · {r.new_to_order:,.0f} to order" if r.new_to_order > 0 else ""}</div></div>
            </div>""")
        st.markdown('<div class="feed">' + "".join(cards) + "</div>", unsafe_allow_html=True)
        with st.expander("Transition detail"):
            st.dataframe(trans, hide_index=True, width="stretch",
                         column_config={c: NUM(c.replace("_", " ").capitalize()) for c in trans.columns
                                        if trans[c].dtype.kind == "f" and c != "ratio"})

    st.write("")
    ui.section("NPD readiness", f"{len(npd_plan)} launches")
    ui.hint("RM needed by = launch date less production lead time. Free stock = usable stock plus open PO, "
            "less the plan requirement until that date. Anything not covered is ordered one lead time earlier.")
    if npd_plan.empty:
        st.info("Add npd and npd_lines sheets to check RM readiness for launches.")
    else:
        for r in npd_plan.itertuples():
            ready = r.lines_to_buy == 0
            color = ui.SAGE if ready else (ui.SIGNAL if r.status.startswith("Order now") else ui.AMBER)
            st.markdown(f"""
            <div class="item" style="grid-template-columns: 1.4fr .8fr .8fr .8fr 1.8fr; margin-top:8px">
              <div><div class="mat">{ui.esc(r.npd_name)}</div><div class="code">{int(r.launch_qty):,} cases</div></div>
              <div><div class="k">Launch</div><div class="v">{fdate(r.launch_date, '%d %b %Y')}</div></div>
              <div><div class="k">RM needed by</div><div class="v">{fdate(r.rm_needed_by, '%d %b %Y')}</div></div>
              <div><div class="k">RM lines</div><div class="v">{r.lines_to_buy} of {r.rm_lines} to buy</div></div>
              <div>{ui.pill(r.status, color)}</div>
            </div>""", unsafe_allow_html=True)
        st.write("")
        st.dataframe(npd_lines, hide_index=True, width="stretch",
                     column_order=["npd_name", "material_desc", "rm_needed", "free_stock", "to_buy", "order_by",
                                   "action", "qty_per_case", "lead_time", "needed_by", "material_code"],
                     column_config={"npd_name": TEXT("NPD"), "material_desc": TEXT("RM", "medium"),
                                    "rm_needed": NUM("RM needed"), "free_stock": NUM("Free stock"),
                                    "to_buy": NUM("To buy"), "order_by": DATE("Order by"), "action": TEXT("Action", "medium"),
                                    "qty_per_case": NUM("Qty / case", "%.3f"), "lead_time": NUM("LT", "%d d"),
                                    "needed_by": DATE("Needed by"), "material_code": TEXT("Code")})

# --------------------------------------------------------------------------
# Material
# --------------------------------------------------------------------------
with tabs[7]:
    options = (cov["material_code"] + " · " + cov["material_desc"]).tolist()
    pick = st.selectbox("Material", options, label_visibility="collapsed")
    code = pick.split(" · ")[0]
    row = cov[cov["material_code"] == code].iloc[0]
    stt = str(row["status"])
    st.markdown(f'<div style="margin:18px 0 6px">{ui.pill(stt, ui.STATUS_COLORS[stt])}</div>'
                f'<div class="headline" style="font-size:52px;max-width:none;margin:6px 0 4px">{ui.esc(row["material_desc"])}</div>'
                f'<div class="subline" style="margin-bottom:18px">{ui.esc(code)} · {ui.esc(row["category"])} · '
                f'lead time {int(row["lead_time"])} days, from {ui.esc(row["lt_source"]).replace("Your", "your")}</div>', unsafe_allow_html=True)
    ui.stats_row([("Usable stock", f"{row['usable_stock']:,.0f} {row['uom']}"), ("Plan requirement", f"{row['total_req']:,.0f}"),
                  ("Open PO · PR", f"{row['open_po']:,.0f} · {row['open_pr']:,.0f}"),
                  ("Covered till (qty)", fdate(row["covered_till_po"], "%d %b %Y") if pd.notna(row["covered_till_po"]) else "Whole plan"),
                  ("Stock out by ETA", fdate(row["stockout_date"], "%d %b %Y") if pd.notna(row["stockout_date"]) else "None")],
                 small=True)
    if row["action"]:
        ui.hint(f"<b>Next step</b> · {ui.esc(row['action'])}")

    p = proj[proj["material_code"] == code]
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=p["date"], y=p["stock_only"], name="Stock only", line=dict(color=ui.FAINT, dash="dot", width=1.5)))
    fig.add_trace(go.Scatter(x=p["date"], y=p["with_po_pr"], name="With PO and PR", line=dict(color=ui.STEEL, dash="dash", width=1.5)))
    fig.add_trace(go.Scatter(x=p["date"], y=p["with_po"].clip(lower=0), name="With PO", line=dict(color=ui.INK, width=2.5),
                             fill="tozeroy", fillcolor="rgba(20,20,20,.06)"))
    neg = p["with_po"].clip(upper=0)
    if (neg < 0).any():
        fig.add_trace(go.Scatter(x=p["date"], y=neg, name="Shortfall", line=dict(color=ui.SIGNAL, width=2),
                                 fill="tozeroy", fillcolor="rgba(232,65,44,.12)"))
    for col, name, color in [("po_receipt", "PO receipt", ui.INK), ("pr_receipt", "PR receipt", ui.STEEL)]:
        rec = p[p[col] > 0]
        if not rec.empty:
            fig.add_trace(go.Bar(x=rec["date"], y=rec[col], name=name, marker_color=color, opacity=.35, width=86400000 * 1.5))
    fig.add_hline(y=0, line_color=ui.INK, line_width=1)
    fig.update_layout(title="Stock projection", yaxis_title=row["uom"], hovermode="x unified")
    chart(fig, 420)

    c1, c2 = st.columns(2, gap="medium")
    with c1:
        st.markdown("**Month by month**")
        mm = monthly[monthly["material_code"] == code]
        st.dataframe(mm, hide_index=True, width="stretch",
                     column_order=["month", "opening", "requirement", "arrivals", "closing", "short_qty", "buy_qty", "order_by"],
                     column_config={"month": TEXT("Month"), "opening": NUM("Opening"), "requirement": NUM("RPP"),
                                    "arrivals": NUM("PO arrivals"), "closing": NUM("Closing"), "short_qty": NUM("Short"),
                                    "buy_qty": NUM("To buy"), "order_by": DATE("Order by")})
    with c2:
        st.markdown("**Open POs and PRs**")
        lines = pd.concat([
            po_check[po_check["material_code"] == code].assign(doc="PO", number=lambda d: d["po_number"], date=lambda d: d["eta_used"])[
                ["doc", "number", "qty", "date", "needed_by", "check"]],
            pr_plan[pr_plan["material_code"] == code].assign(doc="PR", number=lambda d: d["pr_number"],
                                                             date=lambda d: d["expected_delivery"], check=lambda d: d["action"])[
                ["doc", "number", "qty", "date", "needed_by", "check"]],
        ])
        st.dataframe(lines, hide_index=True, width="stretch",
                     column_config={"doc": TEXT("Type"), "number": TEXT("Number"), "qty": NUM("Qty"),
                                    "date": DATE("Arrives"), "needed_by": DATE("Needed by"), "check": TEXT("Check", "large")})
    st.markdown("**Batches**")
    b = ageing[ageing["material_code"] == code]
    st.dataframe(b.assign(band=flagged(b["band"], AGEING_FLAG)), hide_index=True, width="stretch",
                 column_order=["band", "batch", "location", "stock_type", "qty", "expiry_date", "days_to_expiry",
                               "at_risk_qty", "action"],
                 column_config={"band": TEXT("Shelf life"), "batch": TEXT("Batch"), "location": TEXT("Location"),
                                "stock_type": TEXT("Stock type"), "qty": NUM("Qty"), "expiry_date": DATE("Expiry"),
                                "days_to_expiry": NUM("Days left", "%d"), "at_risk_qty": NUM("At risk"),
                                "action": TEXT("Action", "large")})

# --------------------------------------------------------------------------
# Export
# --------------------------------------------------------------------------
with tabs[8]:
    ui.section("Export", "one workbook")
    ui.hint("Every table in this analysis in one Excel file: coverage, monthly buy plan, PO check, PR conversion, "
            "TCS, ageing, SLOB, transitions and NPD. Ready to circulate as the daily RM update.")
    st.download_button("Download RM analysis  ↓", data=to_excel(results), file_name=f"RM_analysis_{pdate:%Y%m%d}.xlsx",
                       type="primary", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

st.markdown(f'<div class="foot"><span>RM Planning Analyzer</span><span>Snapshot {pdate:%d %b %Y} · '
            f'{int(S["materials"])} RMs · plan to {plan_end:%d %b %Y}</span></div>', unsafe_allow_html=True)
