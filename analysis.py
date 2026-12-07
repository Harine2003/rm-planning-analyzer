"""Core calculations for the RM Planning Analyzer.

No Streamlit imports here, so the planning logic can be tested and reused on
its own.

Required sheets
    materials     material_code, material_desc, category, uom, unit_cost [, lead_time_days]
    stock         material_code, batch, location, stock_type (Unrestricted / QI / Blocked), qty, expiry_date
    requirements  material_code, month (YYYY-MM), req_qty           (the RPP, up to 6 months)
    open_po       material_code, po_number, qty, eta, supplier [, order_date, revised_eta]

Optional sheets
    open_pr       material_code, pr_number, qty, release_date
    transitions   old_material, new_material, switch_date, ratio, new_lead_time_days
    npd           npd_name, launch_date, launch_qty, production_lead_days
    npd_lines     npd_name, material_code, qty_per_case
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

import numpy as np
import pandas as pd

SHEETS: dict[str, list[str]] = {
    "materials": ["material_code", "material_desc", "category", "uom", "unit_cost"],
    "stock": ["material_code", "batch", "location", "stock_type", "qty", "expiry_date"],
    "requirements": ["material_code", "month", "req_qty"],
    "open_po": ["material_code", "po_number", "qty", "eta", "supplier"],
}
OPTIONAL_SHEETS: dict[str, list[str]] = {
    "open_pr": ["material_code", "pr_number", "qty", "release_date"],
    "transitions": ["old_material", "new_material", "switch_date", "ratio", "new_lead_time_days"],
    "npd": ["npd_name", "launch_date", "launch_qty", "production_lead_days"],
    "npd_lines": ["npd_name", "material_code", "qty_per_case"],
}

STATUS_ORDER = ["Not covered", "PO arrives late", "Covered only if PR converted",
                "Covered with PO", "Covered by stock", "No requirement"]
AGEING_ORDER = ["Expired", "Revalidate", "Prioritise", "Up to 6 months", "Above 6 months", "No expiry"]
MAX_MONTHS = 6


@dataclass(frozen=True)
class Settings:
    planning_date: pd.Timestamp
    tcs_days: int = 45                 # target days of cover, one number for all RMs
    tcs_tolerance_pct: int = 20        # within TCS = cover inside TCS ± this %
    slob_cover_days: int = 180         # cover above this counts as slow moving
    reval_days: int = 30               # 0 to N days of shelf life left: QC revalidation
    prioritise_days: int = 90          # up to N days: prioritise for production
    default_lead_time: int = 30        # when no override and no PO history
    early_po_days: int = 30            # PO landing this much before need: could defer
    exclude_expired: bool = False      # treat expired batches as not usable


# --------------------------------------------------------------------------
# Loading and cleaning
# --------------------------------------------------------------------------
def _clean_cols(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    return df


def load_workbook(file) -> dict[str, pd.DataFrame]:
    sheets = pd.read_excel(file, sheet_name=None)
    return {name.strip().lower(): _clean_cols(df) for name, df in sheets.items()}


def validate(data: dict[str, pd.DataFrame]) -> list[str]:
    errors = []
    for sheet, cols in SHEETS.items():
        if sheet not in data:
            errors.append(f"Missing sheet '{sheet}'.")
            continue
        missing = [c for c in cols if c not in data[sheet].columns]
        if missing:
            errors.append(f"Sheet '{sheet}' is missing columns: {', '.join(missing)}.")
    for sheet, cols in OPTIONAL_SHEETS.items():
        if sheet in data and len(data[sheet]):
            missing = [c for c in cols if c not in data[sheet].columns]
            if missing:
                errors.append(f"Optional sheet '{sheet}' is missing columns: {', '.join(missing)}.")
    return errors


def _code(s: pd.Series) -> pd.Series:
    return s.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)


def _num(s: pd.Series, default=0.0) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").fillna(default)


def _date(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s, errors="coerce").dt.normalize()


def prepare(data: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    d = {k: _clean_cols(data[k]) for k in SHEETS}
    for k, cols in OPTIONAL_SHEETS.items():
        d[k] = _clean_cols(data[k]) if k in data and len(data[k]) else pd.DataFrame(columns=cols)

    for k in ["materials", "stock", "requirements", "open_po", "open_pr", "npd_lines"]:
        d[k]["material_code"] = _code(d[k]["material_code"])

    m = d["materials"].drop_duplicates("material_code").copy()
    m["unit_cost"] = _num(m["unit_cost"])
    m["lead_time_days"] = pd.to_numeric(m["lead_time_days"], errors="coerce") if "lead_time_days" in m else np.nan
    d["materials"] = m

    s = d["stock"]
    s["qty"] = _num(s["qty"])
    s["expiry_date"] = _date(s["expiry_date"])
    s["stock_type"] = s["stock_type"].astype(str).str.strip()
    s["batch"] = s["batch"].astype(str)

    r = d["requirements"]
    r["req_qty"] = _num(r["req_qty"])
    r["month"] = pd.to_datetime(r["month"].astype(str), errors="coerce").dt.to_period("M")
    d["requirements"] = r.dropna(subset=["month"])

    p = d["open_po"]
    p["qty"] = _num(p["qty"])
    p["po_number"] = _code(p["po_number"])
    for c in ["eta", "order_date", "revised_eta"]:
        p[c] = _date(p[c]) if c in p.columns else pd.NaT

    pr = d["open_pr"]
    pr["qty"] = _num(pr["qty"])
    pr["pr_number"] = _code(pr["pr_number"])
    pr["release_date"] = _date(pr["release_date"])

    t = d["transitions"]
    for c in ["old_material", "new_material"]:
        t[c] = _code(t[c])
    t["switch_date"] = _date(t["switch_date"])
    t["ratio"] = pd.to_numeric(t["ratio"], errors="coerce")
    t["new_lead_time_days"] = pd.to_numeric(t["new_lead_time_days"], errors="coerce")

    n = d["npd"]
    n["launch_date"] = _date(n["launch_date"])
    n["launch_qty"] = _num(n["launch_qty"])
    n["production_lead_days"] = pd.to_numeric(n["production_lead_days"], errors="coerce")
    d["npd_lines"]["qty_per_case"] = _num(d["npd_lines"]["qty_per_case"])
    return d


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _run_out_index(cum_demand: np.ndarray, qty: float) -> int:
    """First day index on which cumulative demand exceeds qty, or -1 if never in the plan."""
    hit = np.nonzero(cum_demand > qty + 1e-9)[0]
    return int(hit[0]) if hit.size else -1


def _fmt(d) -> str:
    return pd.Timestamp(d).strftime("%d %b %Y")


# --------------------------------------------------------------------------
# Main analysis
# --------------------------------------------------------------------------
def analyze(data: dict[str, pd.DataFrame], cfg: Settings) -> dict[str, pd.DataFrame]:
    d = prepare(data)
    start = pd.Timestamp(cfg.planning_date).normalize()

    # ---- Plan window: requirement months from the planning month, up to 6.
    # Month 1 counts only the days left from the planning date.
    req = d["requirements"]
    months = sorted(p for p in req["month"].unique() if p >= start.to_period("M"))[:MAX_MONTHS]
    if not months:
        months = [start.to_period("M")]
    end = months[-1].end_time.normalize()
    dates = pd.date_range(start, end, freq="D")
    H = len(dates)
    month_of_day = dates.to_period("M")

    # ---- Material master
    mat = d["materials"].set_index("material_code")
    codes = sorted(set(mat.index) | set(d["stock"]["material_code"]) | set(req["material_code"]))
    mat = mat.reindex(codes)
    mat["material_desc"] = mat["material_desc"].fillna("(not in master)")
    mat["category"] = mat["category"].fillna("Unmapped")
    mat["uom"] = mat["uom"].fillna("")
    mat["unit_cost"] = mat["unit_cost"].fillna(0.0)
    idx = {c: i for i, c in enumerate(codes)}
    n = len(codes)

    # ---- Lead time: your override, else average of past POs, else the default
    po = d["open_po"].copy()
    hist = po.dropna(subset=["order_date", "eta"])
    hist = hist.assign(lt=(hist["eta"] - hist["order_date"]).dt.days)
    hist_lt = hist[hist["lt"] >= 0].groupby("material_code")["lt"].mean().round()
    lead_time, lt_source = [], []
    for c in codes:
        ov = mat.at[c, "lead_time_days"]
        if pd.notna(ov):
            lead_time.append(int(ov)); lt_source.append("Your override")
        elif c in hist_lt.index:
            lead_time.append(int(hist_lt[c])); lt_source.append("Past POs")
        else:
            lead_time.append(int(cfg.default_lead_time)); lt_source.append("Default")
    lead_time = np.array(lead_time)
    lt_map = dict(zip(codes, lead_time))

    # ---- Stock: usable = everything except blocked (unrestricted + QI, all locations)
    stock = d["stock"].copy()
    stock["blocked"] = stock["stock_type"].str.lower().str.contains("block")
    stock["is_qi"] = stock["stock_type"].str.upper().str.contains("QI")
    stock["expired"] = stock["expiry_date"].notna() & (stock["expiry_date"] < start)
    stock["usable"] = ~stock["blocked"]
    if cfg.exclude_expired:
        stock["usable"] &= ~stock["expired"]

    def by_code(mask):
        return stock[mask].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0).to_numpy()

    usable = by_code(stock["usable"])
    qi = by_code(stock["usable"] & stock["is_qi"])
    blocked = by_code(stock["blocked"])
    expiring_in_plan = by_code(stock["usable"] & stock["expiry_date"].between(start, end))

    # ---- Demand per day (monthly RPP spread evenly over the days of the month)
    rate = req[req["month"].isin(months)].groupby(["material_code", "month"], as_index=False)["req_qty"].sum()
    rate["daily"] = rate["req_qty"] / rate["month"].dt.days_in_month
    pivot = rate.pivot(index="material_code", columns="month", values="daily").reindex(codes).fillna(0.0)
    dem = np.zeros((n, H))
    for j, p in enumerate(month_of_day):
        if p in pivot.columns:
            dem[:, j] = pivot[p].to_numpy()
    cum_dem = dem.cumsum(axis=1)
    total_req = cum_dem[:, -1]
    avg_daily = total_req / H
    month_req = {p: dem[:, month_of_day == p].sum(axis=1) for p in months}

    # ---- Open PO lines: ETA used = revised ETA if given, else PO date (overdue lands today)
    po = po[po["material_code"].isin(idx)].copy()
    po["overdue"] = po["eta"].notna() & (po["eta"] < start) & po["revised_eta"].isna()
    po["eta_used"] = po["revised_eta"].where(po["revised_eta"].notna(), po["eta"].clip(lower=start))
    rec_po = np.zeros((n, H))
    for r in po.itertuples():
        if pd.notna(r.eta_used):
            day = max(0, (r.eta_used - start).days)
            if day < H:
                rec_po[idx[r.material_code], day] += r.qty
    po_total = po.groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0).to_numpy()
    po_overdue = po[po["overdue"]].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0).to_numpy()
    next_eta = po.groupby("material_code")["eta_used"].min().reindex(codes)

    # ---- Open PR lines: expected delivery = later of today and release date, plus lead time
    pr = d["open_pr"]
    pr = pr[pr["material_code"].isin(idx)].copy()
    pr["lead_time"] = pr["material_code"].map(lt_map).astype(float)
    pr["expected_delivery"] = (pr["release_date"].fillna(start).clip(lower=start)
                               + pd.to_timedelta(pr["lead_time"], unit="D"))
    pr_total = pr.groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0).to_numpy()
    rec_pr = np.zeros((n, H))
    for r in pr.itertuples():
        day = (r.expected_delivery - start).days
        if 0 <= day < H:
            rec_pr[idx[r.material_code], day] += r.qty

    bal_stock = usable[:, None] - cum_dem
    bal_po = bal_stock + rec_po.cumsum(axis=1)
    bal_all = bal_po + rec_pr.cumsum(axis=1)

    # ---- Coverage per material
    rows = []
    for i, c in enumerate(codes):
        lt = int(lead_time[i])
        has_req = total_req[i] > 0
        if not has_req:
            status = "No requirement"
        elif usable[i] >= total_req[i]:
            status = "Covered by stock"
        elif usable[i] + po_total[i] >= total_req[i]:
            status = "PO arrives late" if (bal_po[i] < -1e-9).any() else "Covered with PO"
        elif usable[i] + po_total[i] + pr_total[i] >= total_req[i]:
            status = "Covered only if PR converted"
        else:
            status = "Not covered"

        def till(q):
            k = _run_out_index(cum_dem[i], q)
            return pd.NaT if (k < 0 or not has_req) else dates[k] - pd.Timedelta(days=1)

        neg = np.nonzero(bal_po[i] < -1e-9)[0]
        stockout = dates[neg[0]] if neg.size else pd.NaT
        short_after_po = max(0.0, total_req[i] - usable[i] - po_total[i])
        in_pr = min(short_after_po, pr_total[i])
        extra = max(0.0, short_after_po - in_pr)
        order_by = stockout - pd.Timedelta(days=lt) if pd.notna(stockout) else pd.NaT

        if status == "Not covered":
            action = "Order now, past due" if order_by <= start else f"Order by {_fmt(order_by)}"
            action += (f"; convert open PR ({in_pr:,.0f}) and raise {extra:,.0f} more" if in_pr > 0
                       else f"; raise {extra:,.0f}")
        elif status == "PO arrives late":
            action = f"Expedite: stock runs out {_fmt(stockout)}"
            if pd.notna(next_eta[c]):
                action += f", next PO lands {_fmt(next_eta[c])}"
        elif status == "Covered only if PR converted":
            action = "Convert open PR in time (see PR conversion)"
        else:
            action = ""
        if po_overdue[i] > 0 and has_req:
            action = (action + "; " if action else "") + "confirm ETA of overdue PO"

        rows.append({
            "material_code": c, "material_desc": mat.at[c, "material_desc"], "category": mat.at[c, "category"],
            "uom": mat.at[c, "uom"], "status": status,
            "covered_till_stock": till(usable[i]), "covered_till_po": till(usable[i] + po_total[i]),
            "covered_till_all": till(usable[i] + po_total[i] + pr_total[i]),
            "stockout_date": stockout, "days_to_stockout": int(neg[0]) if neg.size else np.nan,
            "inside_lead_time": bool(neg.size and neg[0] <= lt),
            "usable_stock": usable[i], "qi_stock": qi[i], "blocked_stock": blocked[i], "total_req": total_req[i],
            **{f"Req {p.strftime('%b %y')}": month_req[p][i] for p in months},
            "open_po": po_total[i], "overdue_po": po_overdue[i], "next_po_eta": next_eta[c], "open_pr": pr_total[i],
            "short_after_po": short_after_po, "in_open_pr": in_pr, "extra_to_raise": extra,
            "lead_time": lt, "lt_source": lt_source[i], "order_by": order_by,
            "expiring_in_plan": expiring_in_plan[i], "action": action,
        })
    coverage = pd.DataFrame(rows)
    coverage["status"] = pd.Categorical(coverage["status"], STATUS_ORDER, ordered=True)
    coverage = coverage.sort_values(["status", "stockout_date", "material_code"]).reset_index(drop=True)

    # ---- Monthly shorts and buy plan
    mrows = []
    opening = usable.copy()
    prev_cum = np.zeros(n)
    for p in months:
        mask = month_of_day == p
        m_start, m_end = dates[mask][0], dates[mask][-1]
        arrivals = rec_po[:, mask].sum(axis=1)
        closing = opening + arrivals - month_req[p]
        short = np.maximum(0, -closing)
        pr_by = (pr[pr["expected_delivery"] <= m_end].groupby("material_code")["qty"].sum()
                 .reindex(codes).fillna(0.0).to_numpy())
        cum_after_pr = np.maximum(0, short - pr_by)
        buy = np.maximum(0, cum_after_pr - prev_cum)
        for i, c in enumerate(codes):
            if total_req[i] <= 0:
                continue
            ob = m_start - pd.Timedelta(days=int(lead_time[i]))
            mrows.append({
                "material_code": c, "material_desc": mat.at[c, "material_desc"], "category": mat.at[c, "category"],
                "month": p.strftime("%b %y"), "month_start": m_start, "opening": opening[i],
                "requirement": month_req[p][i], "arrivals": arrivals[i], "closing": closing[i], "short_qty": short[i],
                "short_after_pr": cum_after_pr[i], "buy_qty": buy[i],
                "order_by": ob if buy[i] > 0 else pd.NaT, "order_now": bool(buy[i] > 0 and ob <= start),
            })
        opening, prev_cum = closing, cum_after_pr
    monthly = pd.DataFrame(mrows)

    # ---- PO delivery check: needed by = day stock plus earlier arrivals run out
    po_rows = []
    for c, grp in po.sort_values(["material_code", "eta_used"]).groupby("material_code"):
        i, before = idx[c], 0.0
        for r in grp.itertuples():
            k = _run_out_index(cum_dem[i], usable[i] + before) if total_req[i] > 0 else -1
            needed = dates[k] if k >= 0 else pd.NaT
            if pd.isna(needed):
                check = "Not needed in plan: could defer or cancel"
            elif r.eta_used > needed:
                check = f"Late by {(r.eta_used - needed).days} days: expedite"
            elif (needed - r.eta_used).days > cfg.early_po_days:
                check = f"Early by {(needed - r.eta_used).days} days: could defer"
            else:
                check = "On time"
            po_rows.append({
                "po_number": r.po_number, "material_code": c, "material_desc": mat.at[c, "material_desc"],
                "supplier": r.supplier, "qty": r.qty, "po_date": r.eta, "revised_eta": r.revised_eta,
                "eta_used": r.eta_used, "overdue": bool(r.overdue), "needed_by": needed, "check": check,
            })
            before += r.qty
    po_check = pd.DataFrame(po_rows, columns=["po_number", "material_code", "material_desc", "supplier", "qty",
                                              "po_date", "revised_eta", "eta_used", "overdue", "needed_by", "check"])

    # ---- PR conversion: needed by = day stock + all POs + earlier PRs run out
    pr_rows = []
    for c, grp in pr.sort_values(["material_code", "release_date"]).groupby("material_code"):
        i, lt = idx[c], int(lead_time[idx[c]])
        before = usable[i] + po_total[i]
        for r in grp.itertuples():
            k = _run_out_index(cum_dem[i], before) if total_req[i] > 0 else -1
            needed = dates[k] if k >= 0 else pd.NaT
            if pd.isna(needed):
                convert_by, act, check = pd.NaT, "Not needed in plan: hold or cancel", "Not needed in plan"
            else:
                convert_by = needed - pd.Timedelta(days=lt)
                act = "Convert now" if convert_by <= start else f"Convert by {_fmt(convert_by)}"
                gap = (r.expected_delivery - needed).days
                check = (f"Late by {gap} days: convert now and ask for faster delivery" if gap > 0
                         else f"Early by {-gap} days" if -gap > cfg.early_po_days else "On time")
            pr_rows.append({
                "pr_number": r.pr_number, "material_code": c, "material_desc": mat.at[c, "material_desc"],
                "qty": r.qty, "release_date": r.release_date, "lead_time": lt, "needed_by": needed,
                "convert_by": convert_by, "expected_delivery": r.expected_delivery, "action": act, "check": check,
            })
            before += r.qty
    pr_plan = pd.DataFrame(pr_rows, columns=["pr_number", "material_code", "material_desc", "qty", "release_date",
                                             "lead_time", "needed_by", "convert_by", "expected_delivery", "action", "check"])

    # ---- TCS adherence: within = cover inside TCS ± tolerance
    tol = cfg.tcs_tolerance_pct / 100
    with np.errstate(divide="ignore", invalid="ignore"):
        cover = np.where(avg_daily > 0, usable / avg_daily, np.nan)
        cover_po = np.where(avg_daily > 0, (usable + po_total) / avg_daily, np.nan)
    tcs_status = np.select(
        [avg_daily <= 0, cover < cfg.tcs_days * (1 - tol), cover > cfg.tcs_days * (1 + tol)],
        ["No demand", "Below TCS", "Above TCS"], default="Within TCS")
    tcs = pd.DataFrame({
        "material_code": codes, "material_desc": mat["material_desc"].to_numpy(), "category": mat["category"].to_numpy(),
        "usable_stock": usable, "avg_daily_req": avg_daily, "cover_days": cover, "cover_days_with_po": cover_po,
        "tcs_days": cfg.tcs_days, "gap_days": cover - cfg.tcs_days,
        "qty_to_reach_tcs": np.where(avg_daily > 0, np.maximum(0, cfg.tcs_days * avg_daily - usable), np.nan),
        "qty_above_band": np.where(avg_daily > 0, np.maximum(0, usable - cfg.tcs_days * (1 + tol) * avg_daily), np.nan),
        "stock_value": usable * mat["unit_cost"].to_numpy(), "status": tcs_status,
    })
    tcs = tcs[~((tcs["status"] == "No demand") & (tcs["usable_stock"] <= 0))].reset_index(drop=True)

    # ---- Ageing: windows from settings; batches consumed first expiry first out against the plan
    def cum_until(i, days):
        if days <= 0:
            return 0.0
        if days <= H:
            return cum_dem[i, days - 1]
        return cum_dem[i, -1] + avg_daily[i] * (days - H)

    ag = stock.copy()
    ag["days_to_expiry"] = (ag["expiry_date"] - start).dt.days
    ag["consumable_qty"] = 0.0
    live = ag[ag["usable"] & ~ag["expired"] & ag["material_code"].isin(idx)]
    for c, grp in live.sort_values("expiry_date", na_position="last").groupby("material_code", sort=False):
        i, used = idx[c], 0.0
        for k, row in grp.iterrows():
            if pd.isna(row["days_to_expiry"]):
                ag.at[k, "consumable_qty"] = row["qty"]
                continue
            take = min(row["qty"], max(0.0, cum_until(i, int(row["days_to_expiry"]) + 1) - used))
            ag.at[k, "consumable_qty"] = take
            used += take
    ag["at_risk_qty"] = (ag["qty"] - ag["consumable_qty"]).clip(lower=0)
    ag.loc[ag["expiry_date"].isna(), "at_risk_qty"] = 0.0
    dte = ag["days_to_expiry"]
    ag["band"] = np.select(
        [dte.isna(), dte < 0, dte <= cfg.reval_days, dte <= cfg.prioritise_days, dte <= 180],
        ["No expiry", "Expired", "Revalidate", "Prioritise", "Up to 6 months"], default="Above 6 months")
    ag["band"] = pd.Categorical(ag["band"], AGEING_ORDER, ordered=True)

    def ageing_action(r):
        if r["blocked"]:
            return "Blocked: QA decision pending"
        if r["band"] == "Expired":
            return "Expired: QC revalidation or write off"
        if r["band"] == "Revalidate":
            return "Raise revalidation request to QC"
        if r["band"] == "Prioritise":
            return "Prioritise for production" + (" (part will not be used in time)" if r["at_risk_qty"] > 0 else "")
        if r["at_risk_qty"] > 0:
            return "Will not be used before expiry: plan liquidation"
        return "OK"

    ag["action"] = ag.apply(ageing_action, axis=1)
    ag = ag.merge(mat[["material_desc", "category", "uom", "unit_cost"]], left_on="material_code",
                  right_index=True, how="left")
    ag["stock_value"] = ag["qty"] * ag["unit_cost"].fillna(0)
    ag["at_risk_value"] = ag["at_risk_qty"] * ag["unit_cost"].fillna(0)
    ageing = ag[["material_code", "material_desc", "category", "batch", "location", "stock_type", "qty", "uom",
                 "expiry_date", "days_to_expiry", "band", "consumable_qty", "at_risk_qty", "stock_value",
                 "at_risk_value", "action"]].sort_values(["band", "days_to_expiry"]).reset_index(drop=True)

    # ---- SLOB
    unit_cost = mat["unit_cost"].to_numpy()
    slob_class = np.select(
        [(total_req <= 0) & (usable > 0), (avg_daily > 0) & (np.nan_to_num(cover) > cfg.slob_cover_days)],
        ["Non moving", "Slow moving"], default="Active")
    excess = np.where(slob_class == "Non moving", usable, np.maximum(0.0, usable - avg_daily * cfg.slob_cover_days))
    slob = pd.DataFrame({
        "material_code": codes, "material_desc": mat["material_desc"].to_numpy(), "category": mat["category"].to_numpy(),
        "usable_stock": usable, "total_req": total_req, "cover_days": cover, "excess_qty": excess,
        "unit_cost": unit_cost, "stock_value": usable * unit_cost, "excess_value": excess * unit_cost,
        "slob_class": slob_class,
    })
    slob = slob[slob["usable_stock"] > 0].sort_values("excess_value", ascending=False).reset_index(drop=True)

    # ---- RM transitions: old RM to new RM
    trows = []
    for r in d["transitions"].itertuples():
        old, new = r.old_material, r.new_material
        sw = r.switch_date if pd.notna(r.switch_date) else start
        ratio = float(r.ratio) if pd.notna(r.ratio) else 1.0
        new_lt = (int(r.new_lead_time_days) if pd.notna(r.new_lead_time_days)
                  else int(lt_map[new]) if new in idx else cfg.default_lead_time)
        if old in idx:
            i = idx[old]
            o_stock, o_po, o_pr, o_total = usable[i], po_total[i], pr_total[i], total_req[i]
            o_need = cum_until(i, (sw - start).days)
        else:
            o_stock = o_po = o_pr = o_total = o_need = 0.0
        moved = max(0.0, o_total - o_need)
        cut_po = max(0.0, min(o_po, o_stock + o_po - o_need))
        leftover = max(0.0, o_stock - o_need)
        still_buy = max(0.0, o_need - o_stock - o_po)
        if still_buy > 0:
            old_act = f"Buy only {still_buy:,.0f} more before switch" + (", use the open PR and cancel the rest" if o_pr > 0 else "")
        elif cut_po > 0:
            old_act = f"Cut PO by {cut_po:,.0f}" + ("; cancel open PR" if o_pr > 0 else "")
        elif leftover > 0:
            old_act = f"{leftover:,.0f} left at switch: plan use up or liquidation"
        else:
            old_act = "Balanced" + ("; cancel open PR" if o_pr > 0 else "")
        if new in idx:
            j = idx[new]
            n_have, n_own, new_desc = usable[j] + po_total[j], total_req[j], mat.at[new, "material_desc"]
        else:
            n_have, n_own, new_desc = 0.0, 0.0, "New code, no stock or plan yet"
        n_need = moved * ratio + n_own
        n_order = max(0.0, n_need - n_have)
        n_by = sw - pd.Timedelta(days=new_lt)
        new_act = ("New RM covered" if n_order <= 0 else
                   "Order now, past due" if n_by <= start else f"Order by {_fmt(n_by)}")
        trows.append({
            "old_material": old, "old_desc": mat.at[old, "material_desc"] if old in idx else "Not in list",
            "new_material": new, "new_desc": new_desc, "switch_date": sw, "ratio": ratio,
            "old_stock": o_stock, "old_open_po": o_po, "old_open_pr": o_pr, "old_need_before_switch": o_need,
            "moves_to_new": moved, "old_po_to_cut": cut_po, "old_leftover": leftover, "old_still_to_buy": still_buy,
            "old_action": old_act, "new_stock_po": n_have, "new_need": n_need, "new_to_order": n_order,
            "new_order_by": n_by if n_order > 0 else pd.NaT, "new_action": new_act,
        })
    transitions = pd.DataFrame(trows)

    # ---- NPD readiness: free stock = usable + open PO less plan requirement until the RM is needed
    npd_rows, line_rows = [], []
    for r in d["npd"].itertuples():
        plead = int(r.production_lead_days) if pd.notna(r.production_lead_days) else 15
        needed_by = r.launch_date - pd.Timedelta(days=plead) if pd.notna(r.launch_date) else pd.NaT
        lines = d["npd_lines"][d["npd_lines"]["npd_name"] == r.npd_name]
        buy_dates = []
        for ln in lines.itertuples():
            c, need = ln.material_code, ln.qty_per_case * r.launch_qty
            if c in idx and pd.notna(needed_by):
                i = idx[c]
                free = max(0.0, usable[i] + po_total[i] - cum_until(i, (needed_by - start).days))
                lt, desc = int(lead_time[i]), mat.at[c, "material_desc"]
            else:
                free, lt, desc = 0.0, cfg.default_lead_time, "New RM, not in stock list"
            buy = max(0.0, need - free)
            ob = needed_by - pd.Timedelta(days=lt) if pd.notna(needed_by) else pd.NaT
            act = ("Covered from free stock" if buy <= 0 else
                   "Order now, past due" if ob <= start else f"Order by {_fmt(ob)}")
            if buy > 0:
                buy_dates.append(ob)
            line_rows.append({"npd_name": r.npd_name, "material_code": c, "material_desc": desc,
                              "qty_per_case": ln.qty_per_case, "rm_needed": need, "needed_by": needed_by,
                              "free_stock": free, "to_buy": buy, "lead_time": lt,
                              "order_by": ob if buy > 0 else pd.NaT, "action": act})
        earliest = min(buy_dates) if buy_dates else pd.NaT
        status = ("Add RM lines" if len(lines) == 0 else
                  "All RM ready from free stock" if not buy_dates else
                  "Order now, past due" if earliest <= start else
                  f"{len(buy_dates)} RM to order by {_fmt(earliest)}")
        npd_rows.append({"npd_name": r.npd_name, "launch_date": r.launch_date, "launch_qty": r.launch_qty,
                         "rm_needed_by": needed_by, "rm_lines": len(lines), "lines_to_buy": len(buy_dates),
                         "earliest_order_by": earliest, "status": status})
    npd_plan, npd_lines = pd.DataFrame(npd_rows), pd.DataFrame(line_rows)

    # ---- Projection for charts
    projection = pd.DataFrame({
        "material_code": np.repeat(codes, H), "date": np.tile(dates, n),
        "stock_only": bal_stock.ravel(), "with_po": bal_po.ravel(), "with_po_pr": bal_all.ravel(),
        "po_receipt": rec_po.ravel(), "pr_receipt": rec_pr.ravel(),
    })

    # ---- Summary
    with_demand = tcs[tcs["status"] != "No demand"]
    sc = coverage["status"].astype(str).value_counts()
    summary = pd.DataFrame([{
        "planning_date": start.date(), "plan_end": end.date(), "plan_months": len(months), "materials": n,
        "total_stock_value": float((stock["qty"] * stock["material_code"].map(mat["unit_cost"]).fillna(0)).sum()),
        **{f"status: {k}": int(sc.get(k, 0)) for k in STATUS_ORDER},
        "inside_lead_time": int((coverage["inside_lead_time"]
                                 & coverage["status"].isin(["Not covered", "PO arrives late"])).sum()),
        "tcs_adherence_pct": float((with_demand["status"] == "Within TCS").mean() * 100) if len(with_demand) else 0.0,
        "expired_value": float(ageing.loc[ageing["band"] == "Expired", "stock_value"].sum()),
        "near_expiry_value": float(ageing.loc[ageing["band"].isin(["Revalidate", "Prioritise"]), "stock_value"].sum()),
        "at_risk_value": float(ageing["at_risk_value"].sum()),
        "slob_value": float(slob.loc[slob["slob_class"] != "Active", "excess_value"].sum()),
        "po_lines": len(po_check),
        "po_late": int(po_check["check"].str.startswith("Late").sum()) if len(po_check) else 0,
        "po_overdue": int(po_check["overdue"].sum()) if len(po_check) else 0,
        "pr_convert_now": int((pr_plan["action"] == "Convert now").sum()) if len(pr_plan) else 0,
        "order_now_lines": int(monthly["order_now"].sum()) if len(monthly) else 0,
    }])

    return {"summary": summary, "coverage": coverage, "monthly": monthly, "po_check": po_check, "pr_plan": pr_plan,
            "tcs": tcs, "ageing": ageing, "slob": slob, "transitions": transitions, "npd_plan": npd_plan,
            "npd_lines": npd_lines, "projection": projection}


EXPORT_SHEETS = [("summary", "Summary"), ("coverage", "Coverage"), ("monthly", "Monthly plan"),
                 ("po_check", "PO check"), ("pr_plan", "PR conversion"), ("tcs", "TCS"), ("ageing", "Ageing"),
                 ("slob", "SLOB"), ("transitions", "Transitions"), ("npd_plan", "NPD"), ("npd_lines", "NPD lines")]


def to_excel(results: dict[str, pd.DataFrame]) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for key, sheet in EXPORT_SHEETS:
            df = results[key].copy()
            if df.empty:
                continue
            for c in df.columns:
                if isinstance(df[c].dtype, pd.CategoricalDtype):
                    df[c] = df[c].astype(str)
            df.to_excel(xw, sheet_name=sheet, index=False)
            ws = xw.sheets[sheet]
            for col in ws.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in list(col)[:60])
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 48)
            ws.freeze_panes = "A2"
    return buf.getvalue()
