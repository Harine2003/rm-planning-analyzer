"""Core calculations for the RM Planning Analyzer.

This module has no Streamlit imports, so the planning logic can be tested
and reused on its own.

Input is one workbook (or dict of DataFrames) with four sheets:
    materials     material_code, material_desc, category, uom, unit_cost, lead_time_days
    stock         material_code, batch, location, stock_type, qty, expiry_date
    requirements  material_code, month, req_qty
    open_po       material_code, po_number, qty, eta, supplier
"""
from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO

import numpy as np
import pandas as pd

SHEETS: dict[str, list[str]] = {
    "materials": ["material_code", "material_desc", "category", "uom", "unit_cost", "lead_time_days"],
    "stock": ["material_code", "batch", "location", "stock_type", "qty", "expiry_date"],
    "requirements": ["material_code", "month", "req_qty"],
    "open_po": ["material_code", "po_number", "qty", "eta", "supplier"],
}

PRIORITY_ORDER = ["P1 Critical", "P2 High", "P3 Medium", "P4 PO dependent", "OK", "No demand"]
AGEING_ORDER = ["Expired", "0 to 30 days", "1 to 3 months", "3 to 6 months", "Above 6 months", "No expiry"]


@dataclass
class Settings:
    planning_date: pd.Timestamp
    horizon_days: int = 60          # shortage visibility window (2 months by default)
    tcs_days: int = 45              # target days of cover, one number for all RMs
    tcs_tolerance_pct: int = 50     # cover above TCS * (1 + tolerance) counts as excess
    slob_cover_days: int = 180      # cover above this many days counts as slow moving
    exclude_expired: bool = False   # treat expired batches as not usable


# --------------------------------------------------------------------------
# Loading and cleaning
# --------------------------------------------------------------------------
def load_workbook(file) -> dict[str, pd.DataFrame]:
    sheets = pd.read_excel(file, sheet_name=None)
    out = {}
    for name, df in sheets.items():
        df = df.copy()
        df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
        out[name.strip().lower()] = df
    return out


def validate(data: dict[str, pd.DataFrame]) -> list[str]:
    errors = []
    for sheet, cols in SHEETS.items():
        if sheet not in data:
            errors.append(f"Missing sheet '{sheet}'.")
            continue
        missing = [c for c in cols if c not in data[sheet].columns]
        if missing:
            errors.append(f"Sheet '{sheet}' is missing columns: {', '.join(missing)}.")
    return errors


def prepare(data: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    d = {k: data[k].copy() for k in SHEETS}
    for df in d.values():
        df["material_code"] = df["material_code"].astype(str).str.strip()

    m = d["materials"].drop_duplicates("material_code")
    m["unit_cost"] = pd.to_numeric(m["unit_cost"], errors="coerce").fillna(0.0)
    m["lead_time_days"] = pd.to_numeric(m["lead_time_days"], errors="coerce").fillna(30).astype(int)
    d["materials"] = m

    s = d["stock"]
    s["qty"] = pd.to_numeric(s["qty"], errors="coerce").fillna(0.0)
    s["expiry_date"] = pd.to_datetime(s["expiry_date"], errors="coerce")
    s["stock_type"] = s["stock_type"].astype(str).str.strip()
    s["batch"] = s["batch"].astype(str)

    r = d["requirements"]
    r["req_qty"] = pd.to_numeric(r["req_qty"], errors="coerce").fillna(0.0)
    r["month"] = pd.to_datetime(r["month"].astype(str), errors="coerce").dt.to_period("M")
    d["requirements"] = r.dropna(subset=["month"])

    p = d["open_po"]
    p["qty"] = pd.to_numeric(p["qty"], errors="coerce").fillna(0.0)
    p["eta"] = pd.to_datetime(p["eta"], errors="coerce")
    return d


# --------------------------------------------------------------------------
# Building blocks
# --------------------------------------------------------------------------
def _is_blocked(stock_type: pd.Series) -> pd.Series:
    return stock_type.str.lower().str.contains("block")


def _demand_matrix(req, codes, start, horizon):
    """Daily requirement per material for each day in the horizon.

    Monthly requirement is spread evenly over the days of that month.
    Also returns an average daily rate used beyond the horizon.
    """
    dates = pd.date_range(start, periods=horizon, freq="D")
    rate = req.groupby(["material_code", "month"], as_index=False)["req_qty"].sum()
    rate["daily"] = rate["req_qty"] / rate["month"].dt.days_in_month
    pivot = rate.pivot(index="material_code", columns="month", values="daily").reindex(codes).fillna(0.0)

    mat = np.zeros((len(codes), horizon))
    for i, period in enumerate(dates.to_period("M")):
        if period in pivot.columns:
            mat[:, i] = pivot[period].to_numpy()

    future_cols = [c for c in pivot.columns if c >= start.to_period("M")]
    avg_daily = pivot[future_cols].mean(axis=1).to_numpy() if future_cols else np.zeros(len(codes))
    return dates, mat, avg_daily


def _receipt_matrix(po, codes, start, horizon):
    idx = {c: i for i, c in enumerate(codes)}
    mat = np.zeros((len(codes), horizon))
    for row in po.itertuples():
        if row.material_code not in idx or pd.isna(row.eta):
            continue
        day = max(0, (row.eta - start).days)   # overdue POs are assumed to land today
        if day < horizon:
            mat[idx[row.material_code], day] += row.qty
    return mat


# --------------------------------------------------------------------------
# Main analysis
# --------------------------------------------------------------------------
def analyze(data: dict[str, pd.DataFrame], cfg: Settings) -> dict[str, pd.DataFrame]:
    d = prepare(data)
    start = pd.Timestamp(cfg.planning_date).normalize()
    H = int(cfg.horizon_days)

    materials = d["materials"].set_index("material_code")
    codes = sorted(set(materials.index) | set(d["stock"]["material_code"]) | set(d["requirements"]["material_code"]))
    materials = materials.reindex(codes)
    materials["material_desc"] = materials["material_desc"].fillna("(not in master)")
    materials["category"] = materials["category"].fillna("Unmapped")
    materials["uom"] = materials["uom"].fillna("")
    materials["unit_cost"] = materials["unit_cost"].fillna(0.0)
    materials["lead_time_days"] = materials["lead_time_days"].fillna(30).astype(int)

    stock = d["stock"].copy()
    stock["blocked"] = _is_blocked(stock["stock_type"])
    stock["expired"] = stock["expiry_date"].notna() & (stock["expiry_date"] < start)
    stock["usable"] = ~stock["blocked"]
    if cfg.exclude_expired:
        stock["usable"] &= ~stock["expired"]

    usable = stock[stock["usable"]].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0)
    blocked = stock[stock["blocked"]].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0)
    qi = stock[stock["stock_type"].str.upper().str.contains("QI")].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0)

    dates, dem, avg_beyond = _demand_matrix(d["requirements"], codes, start, H)
    rec = _receipt_matrix(d["open_po"], codes, start, H)
    cum_dem = dem.cumsum(axis=1)
    cum_rec = rec.cumsum(axis=1)
    u = usable.to_numpy()
    bal = u[:, None] + cum_rec - cum_dem
    bal_no_po = u[:, None] - cum_dem

    horizon_req = cum_dem[:, -1]
    avg_daily = horizon_req / H

    def first_negative(b):
        neg = b < -1e-9
        has = neg.any(axis=1)
        first = np.where(has, neg.argmax(axis=1), -1)
        return has, first

    short, first_day = first_negative(bal)
    short_np, first_day_np = first_negative(bal_no_po)

    po = d["open_po"]
    po_open = po.groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0)
    next_eta = po.groupby("material_code")["eta"].min().reindex(codes)
    overdue_po = po[po["eta"] < start].groupby("material_code")["qty"].sum().reindex(codes).fillna(0.0)

    # Requirement per calendar month inside the horizon (the 2 month view)
    month_cols = {}
    for p in pd.Index(dates.to_period("M")).unique():
        mask = dates.to_period("M") == p
        month_cols[f"Req {p.strftime('%b %y')}"] = dem[:, mask].sum(axis=1)

    rows = []
    for i, code in enumerate(codes):
        mat = materials.loc[code]
        lt = int(mat["lead_time_days"])
        so_date = dates[first_day[i]] if short[i] else pd.NaT
        so_np_date = dates[first_day_np[i]] if short_np[i] else pd.NaT
        days_to_so = int(first_day[i]) if short[i] else np.nan
        shortage_qty = max(0.0, -bal[i].min())

        if horizon_req[i] <= 0:
            priority, action = "No demand", "No requirement in horizon"
            order_by = pd.NaT
        elif short[i]:
            order_by = so_date - pd.Timedelta(days=lt)
            if days_to_so <= lt:
                priority = "P1 Critical"
                action = "Stock out inside lead time: expedite open PO or find alternate supply"
            else:
                priority = "P2 High" if days_to_so <= 30 else "P3 Medium"
                action = ("Raise PO by " + order_by.strftime("%d %b %Y")) if order_by >= start else "Raise PO now"
            if overdue_po[code] > 0:
                action += "; follow up overdue PO"
        elif short_np[i]:
            priority = "P4 PO dependent"
            order_by = pd.NaT
            action = "Covered only if open PO lands on time; track ETA"
            if overdue_po[code] > 0:
                action = "Covered only by an overdue PO; get firm ETA from Purchase"
        else:
            priority, action, order_by = "OK", "", pd.NaT

        rows.append({
            "material_code": code,
            "material_desc": mat["material_desc"],
            "category": mat["category"],
            "uom": mat["uom"],
            "usable_stock": u[i],
            "qi_stock": qi[code],
            "blocked_stock": blocked[code],
            **{k: v[i] for k, v in month_cols.items()},
            "horizon_req": horizon_req[i],
            "open_po_qty": po_open[code],
            "overdue_po_qty": overdue_po[code],
            "next_po_eta": next_eta[code],
            "stockout_date": so_date,
            "stockout_without_po": so_np_date,
            "days_to_stockout": days_to_so,
            "shortage_qty": shortage_qty,
            "lead_time_days": lt,
            "order_by": order_by,
            "priority": priority,
            "action": action,
        })
    shortage = pd.DataFrame(rows)
    shortage["priority"] = pd.Categorical(shortage["priority"], PRIORITY_ORDER, ordered=True)
    shortage = shortage.sort_values(["priority", "days_to_stockout", "material_code"]).reset_index(drop=True)

    # ---------------- TCS cover ----------------
    unit_cost = materials["unit_cost"].to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        cover = np.where(avg_daily > 0, u / avg_daily, np.inf)
    upper = cfg.tcs_days * (1 + cfg.tcs_tolerance_pct / 100)
    tcs_status = np.select(
        [avg_daily <= 0, cover < cfg.tcs_days, cover <= upper],
        ["No demand", "Below TCS", "Within TCS"],
        default="Above TCS",
    )
    tcs = pd.DataFrame({
        "material_code": codes,
        "material_desc": materials["material_desc"].to_numpy(),
        "category": materials["category"].to_numpy(),
        "usable_stock": u,
        "avg_daily_req": avg_daily,
        "cover_days": np.where(np.isinf(cover), np.nan, cover),
        "tcs_days": cfg.tcs_days,
        "gap_days": np.where(np.isinf(cover), np.nan, cover - cfg.tcs_days),
        "stock_value": u * unit_cost,
        "status": tcs_status,
    })

    # ---------------- Ageing (FEFO) ----------------
    code_idx = {c: i for i, c in enumerate(codes)}

    def cum_demand_until(i, days):
        if days <= 0:
            return 0.0
        if days <= H:
            return cum_dem[i, days - 1]
        rate = avg_beyond[i] if avg_beyond[i] > 0 else avg_daily[i]
        return cum_dem[i, -1] + rate * (days - H)

    ag = stock.copy()
    ag["days_to_expiry"] = (ag["expiry_date"] - start).dt.days
    ag["consumable_qty"] = 0.0
    for code, grp in ag[ag["usable"] & ~ag["expired"]].sort_values("expiry_date", na_position="last").groupby("material_code", sort=False):
        i = code_idx[code]
        used = 0.0
        for idx, row in grp.iterrows():
            if pd.isna(row["days_to_expiry"]):
                ag.at[idx, "consumable_qty"] = row["qty"]
                continue
            room = max(0.0, cum_demand_until(i, int(row["days_to_expiry"]) + 1) - used)
            take = min(row["qty"], room)
            ag.at[idx, "consumable_qty"] = take
            used += take
    ag["at_risk_qty"] = (ag["qty"] - ag["consumable_qty"]).clip(lower=0)
    ag.loc[ag["expiry_date"].isna(), "at_risk_qty"] = 0.0

    dte = ag["days_to_expiry"]
    ag["ageing_bucket"] = np.select(
        [dte.isna(), dte < 0, dte <= 30, dte <= 90, dte <= 180],
        ["No expiry", "Expired", "0 to 30 days", "1 to 3 months", "3 to 6 months"],
        default="Above 6 months",
    )
    ag["ageing_bucket"] = pd.Categorical(ag["ageing_bucket"], AGEING_ORDER, ordered=True)

    def ageing_action(r):
        if r["blocked"]:
            return "Blocked stock: QA decision pending"
        b = r["ageing_bucket"]
        if b == "Expired":
            return "Expired: QA revalidation or write off"
        if b == "0 to 30 days":
            return "Raise QC revalidation request"
        if b == "1 to 3 months":
            return "Prioritise in production" + (" (part will not be consumed in time)" if r["at_risk_qty"] > 0 else "")
        if r["at_risk_qty"] > 0:
            return "Will not be consumed before expiry: plan liquidation"
        return "OK"

    ag["action"] = ag.apply(ageing_action, axis=1)
    ag = ag.merge(materials[["material_desc", "category", "uom", "unit_cost"]], left_on="material_code", right_index=True, how="left")
    ag["stock_value"] = ag["qty"] * ag["unit_cost"]
    ag["at_risk_value"] = ag["at_risk_qty"] * ag["unit_cost"]
    ageing = ag[[
        "material_code", "material_desc", "category", "batch", "location", "stock_type", "qty", "uom",
        "expiry_date", "days_to_expiry", "ageing_bucket", "consumable_qty", "at_risk_qty",
        "stock_value", "at_risk_value", "action",
    ]].sort_values(["ageing_bucket", "days_to_expiry"]).reset_index(drop=True)

    # ---------------- SLOB ----------------
    excess_qty = np.maximum(0.0, u - avg_daily * cfg.slob_cover_days)
    slob_class = np.select(
        [(horizon_req <= 0) & (u > 0), (avg_daily > 0) & (cover > cfg.slob_cover_days)],
        ["Non moving", "Slow moving"],
        default="Active",
    )
    slob = pd.DataFrame({
        "material_code": codes,
        "material_desc": materials["material_desc"].to_numpy(),
        "category": materials["category"].to_numpy(),
        "usable_stock": u,
        "horizon_req": horizon_req,
        "cover_days": np.where(np.isinf(cover), np.nan, cover),
        "excess_qty": np.where(slob_class == "Non moving", u, excess_qty),
        "unit_cost": unit_cost,
        "stock_value": u * unit_cost,
        "slob_class": slob_class,
    })
    slob["excess_value"] = slob["excess_qty"] * slob["unit_cost"]
    slob = slob[slob["usable_stock"] > 0].sort_values("excess_value", ascending=False).reset_index(drop=True)

    # ---------------- Projection (for charts) ----------------
    projection = pd.DataFrame({
        "material_code": np.repeat(codes, H),
        "date": np.tile(dates, len(codes)),
        "balance": bal.ravel(),
        "balance_without_po": bal_no_po.ravel(),
        "receipts": rec.ravel(),
        "requirement": dem.ravel(),
    })

    # ---------------- Summary ----------------
    with_demand = tcs[tcs["status"] != "No demand"]
    summary = pd.DataFrame([{
        "planning_date": start.date(),
        "materials": len(codes),
        "total_stock_value": float((stock["qty"] * stock["material_code"].map(materials["unit_cost"])).sum()),
        "p1_critical": int((shortage["priority"] == "P1 Critical").sum()),
        "p2_high": int((shortage["priority"] == "P2 High").sum()),
        "p3_medium": int((shortage["priority"] == "P3 Medium").sum()),
        "po_dependent": int((shortage["priority"] == "P4 PO dependent").sum()),
        "tcs_adherence_pct": float((with_demand["status"] == "Within TCS").mean() * 100) if len(with_demand) else 0.0,
        "expired_value": float(ageing.loc[ageing["ageing_bucket"] == "Expired", "stock_value"].sum()),
        "near_expiry_value": float(ageing.loc[ageing["ageing_bucket"].isin(["0 to 30 days", "1 to 3 months"]), "stock_value"].sum()),
        "at_risk_value": float(ageing["at_risk_value"].sum()),
        "slob_value": float(slob.loc[slob["slob_class"] != "Active", "excess_value"].sum()),
    }])

    return {
        "summary": summary,
        "shortage": shortage,
        "tcs": tcs,
        "ageing": ageing,
        "slob": slob,
        "projection": projection,
    }


def to_excel(results: dict[str, pd.DataFrame]) -> bytes:
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as xw:
        for name in ["summary", "shortage", "tcs", "ageing", "slob"]:
            df = results[name].copy()
            for c in df.columns:
                if isinstance(df[c].dtype, pd.CategoricalDtype):
                    df[c] = df[c].astype(str)
            df.to_excel(xw, sheet_name=name.upper() if name == "slob" else name.title(), index=False)
            ws = xw.sheets[name.upper() if name == "slob" else name.title()]
            for col in ws.columns:
                width = max(len(str(col[0].value)), *(len(str(c.value)) for c in col[1:50])) if len(col) > 1 else 12
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 50)
            ws.freeze_panes = "A2"
    return buf.getvalue()
