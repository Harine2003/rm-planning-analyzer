"""Generates a fictional RM planning dataset.

All material names, codes, suppliers and numbers are made up. The data is
built relative to a planning date so the demo always shows a realistic mix of
uncovered RMs, late POs, PRs to convert, near expiry batches, slow movers,
an RM transition and an NPD launch.

Run directly to write data/sample_rm_data.xlsx (also the upload template):
    python sample_data.py
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

CATALOGUE = {
    "Herbal Extracts": ["Amla Extract", "Neem Extract", "Tulsi Extract", "Aloe Vera Powder", "Ashwagandha Extract",
                        "Brahmi Extract", "Turmeric Extract", "Shikakai Powder", "Reetha Powder", "Bhringraj Extract"],
    "Oils": ["Coconut Oil", "Mustard Oil", "Almond Oil", "Sesame Oil", "Castor Oil", "Light Liquid Paraffin",
             "Olive Oil", "Sunflower Oil"],
    "Chemicals": ["SLES 70%", "Glycerin IP", "Sodium Chloride", "Citric Acid", "Cetyl Alcohol", "Sodium Benzoate",
                  "Carbomer", "Triethanolamine", "Sorbitol 70%", "Calcium Carbonate", "Silica Abrasive", "CAPB"],
    "Fragrances": ["Fragrance Floral A", "Fragrance Citrus B", "Fragrance Herbal C", "Fragrance Rose D",
                   "Fragrance Jasmine E", "Menthol Crystals"],
    "Colours": ["Colour Green CI 42090", "Colour Yellow CI 19140", "Colour Red CI 16255", "Caramel Colour"],
    "Food Ingredients": ["Honey Raw", "Sugar", "Mango Pulp", "Orange Juice Concentrate", "Pectin", "Guava Pulp",
                         "Apple Juice Concentrate", "Stabiliser Blend"],
}
COST = {"Herbal Extracts": (8, 60), "Oils": (2, 12), "Chemicals": (1, 8), "Fragrances": (20, 90),
        "Colours": (15, 70), "Food Ingredients": (1, 6)}
SUPPLIERS = ["Supplier Alpha", "Supplier Beta", "Supplier Gamma", "Supplier Delta", "Supplier Epsilon"]
LOCATIONS = ["RM Main Store", "RM Store 2", "3PL Warehouse", "Country Store"]
STORIES = ["healthy", "stock_only", "po_late", "pr_only", "not_covered", "excess", "no_demand", "near_expiry"]
STORY_P = [0.28, 0.10, 0.12, 0.10, 0.12, 0.10, 0.06, 0.12]


def make_sample(planning_date=None, seed: int = 11) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp(planning_date or pd.Timestamp.today()).normalize()
    months = pd.period_range(start.to_period("M"), periods=6, freq="M")
    plan_days = (months[-1].end_time.normalize() - start).days + 1

    # ---- materials (lead time blank = derived from PO history or default)
    mats, n = [], 10001
    for cat, names in CATALOGUE.items():
        for name in names:
            mats.append({"material_code": f"RM{n}", "material_desc": name, "category": cat,
                         "uom": "L" if cat == "Oils" else "KG",
                         "unit_cost": round(float(rng.uniform(*COST[cat])), 2),
                         "lead_time_days": int(rng.choice([21, 45, 60])) if rng.random() < 0.15 else np.nan})
            n += 1
    materials = pd.DataFrame(mats)
    codes = materials["material_code"].tolist()
    stories = dict(zip(codes, rng.choice(STORIES, size=len(codes), p=STORY_P)))
    # A replacement RM for the transition demo, with no stock yet
    materials = pd.concat([materials, pd.DataFrame([{
        "material_code": "RM20001", "material_desc": "Fragrance Citrus B2 (new)", "category": "Fragrances",
        "uom": "KG", "unit_cost": 48.0, "lead_time_days": 45}])], ignore_index=True)

    # ---- requirements: six months of RPP
    req_rows, base = [], {}
    for c in codes:
        b = 0.0 if stories[c] == "no_demand" else float(rng.uniform(400, 6000))
        base[c] = b
        for m in months:
            req_rows.append({"material_code": c, "month": m.strftime("%Y-%m"),
                             "req_qty": round(b * rng.uniform(0.8, 1.25)) if b else 0})
    requirements = pd.DataFrame(req_rows)
    daily = {c: base[c] / 30 for c in codes}
    total = {c: daily[c] * plan_days for c in codes}

    stock_rows, po_rows, pr_rows = [], [], []
    po_no, pr_no = 4500001, 1000001

    def add_po(c, qty, eta, revised=None):
        nonlocal po_no
        lead = int(rng.choice([18, 25, 32, 40]))
        po_rows.append({"material_code": c, "po_number": str(po_no), "qty": round(float(qty)),
                        "eta": eta.date(), "supplier": rng.choice(SUPPLIERS),
                        "order_date": (eta - pd.Timedelta(days=lead)).date(),
                        "revised_eta": revised.date() if revised is not None else None})
        po_no += 1

    def add_pr(c, qty, release):
        nonlocal pr_no
        pr_rows.append({"material_code": c, "pr_number": str(pr_no), "qty": round(float(qty)),
                        "release_date": release.date()})
        pr_no += 1

    for c in codes:
        s, dly = stories[c], daily[c] if daily[c] else 40.0
        cover = {"healthy": rng.uniform(35, 70), "stock_only": plan_days * rng.uniform(1.05, 1.3),
                 "po_late": rng.uniform(8, 25), "pr_only": rng.uniform(30, 60), "not_covered": rng.uniform(3, 30),
                 "excess": rng.uniform(230, 420), "no_demand": rng.uniform(20, 120),
                 "near_expiry": rng.uniform(40, 90)}[s]
        qty_total = dly * cover
        nb = int(rng.integers(1, 4))
        for b, q in enumerate(rng.dirichlet(np.ones(nb)) * qty_total):
            if s == "near_expiry" and b == 0:
                left = int(rng.choice([-12, 14, 26, 55, 80]))
            elif s in ("excess", "no_demand") and b == 0:
                left = int(rng.integers(60, 200))
            else:
                left = int(rng.integers(200, 720))
            stock_rows.append({"material_code": c, "batch": f"B{rng.integers(100000, 999999)}",
                               "location": rng.choice(LOCATIONS, p=[0.55, 0.2, 0.15, 0.1]),
                               "stock_type": rng.choice(["Unrestricted", "QI", "Blocked"], p=[0.84, 0.11, 0.05]),
                               "qty": round(float(q), 1),
                               "expiry_date": (start + pd.Timedelta(days=left)).date()})

        need = total[c] - qty_total
        if s == "healthy" and need > 0:
            # POs spread through the plan, landing before each run out
            k = int(rng.integers(2, 4))
            for j in range(k):
                eta = start + pd.Timedelta(days=int(cover * 0.8 + j * (plan_days - cover) / k))
                add_po(c, need / k * 1.25, eta)
        elif s == "po_late":
            eta = start + pd.Timedelta(days=int(cover + rng.integers(10, 30)))
            add_po(c, need * 1.3, eta, revised=eta + pd.Timedelta(days=7) if rng.random() < 0.4 else None)
        elif s == "pr_only":
            add_po(c, need * 0.45, start + pd.Timedelta(days=int(cover * 0.9)))
            add_pr(c, need * 0.45, start - pd.Timedelta(days=int(rng.integers(0, 20))))
            add_pr(c, need * 0.4, start + pd.Timedelta(days=int(rng.integers(20, 60))))
        elif s == "not_covered":
            if rng.random() < 0.6:
                add_po(c, need * 0.3, start + pd.Timedelta(days=int(rng.integers(-6, 40))))
            if rng.random() < 0.5:
                add_pr(c, need * 0.25, start - pd.Timedelta(days=int(rng.integers(0, 15))))
        elif s == "excess" and rng.random() < 0.5:
            add_po(c, dly * 60, start + pd.Timedelta(days=int(rng.integers(10, 40))))  # could defer
        elif s == "near_expiry" and need > 0:
            add_po(c, need * 1.25, start + pd.Timedelta(days=int(cover * 0.85)))

    # A PR with no requirement behind it: hold or cancel
    nd = [c for c in codes if stories[c] == "no_demand"]
    if nd:
        add_pr(nd[0], 500, start - pd.Timedelta(days=5))

    # ---- RM transition: an old fragrance moves to a new code mid plan
    old = materials.loc[materials["material_desc"] == "Fragrance Citrus B", "material_code"].iloc[0]
    if not any(r["material_code"] == old for r in po_rows):
        add_po(old, total[old] * 0.4 if total[old] else 500, start + pd.Timedelta(days=20))
    transitions = pd.DataFrame([{
        "old_material": old, "new_material": "RM20001",
        "switch_date": (start + pd.Timedelta(days=75)).date(), "ratio": 1.0, "new_lead_time_days": 45}])

    # ---- NPD: a launch with three RMs, one of them a new code
    npd = pd.DataFrame([
        {"npd_name": "Herbal Gel 100g", "launch_date": (start + pd.Timedelta(days=95)).date(),
         "launch_qty": 4000, "production_lead_days": 15},
        {"npd_name": "Mango Drink 200ml", "launch_date": (start + pd.Timedelta(days=50)).date(),
         "launch_qty": 6000, "production_lead_days": 10},
    ])
    pick = lambda name: materials.loc[materials["material_desc"] == name, "material_code"].iloc[0]  # noqa: E731
    npd_lines = pd.DataFrame([
        {"npd_name": "Herbal Gel 100g", "material_code": pick("Aloe Vera Powder"), "qty_per_case": 0.35},
        {"npd_name": "Herbal Gel 100g", "material_code": pick("Carbomer"), "qty_per_case": 0.12},
        {"npd_name": "Herbal Gel 100g", "material_code": "RM30001", "qty_per_case": 0.05},
        {"npd_name": "Mango Drink 200ml", "material_code": pick("Mango Pulp"), "qty_per_case": 1.1},
        {"npd_name": "Mango Drink 200ml", "material_code": pick("Sugar"), "qty_per_case": 0.6},
        {"npd_name": "Mango Drink 200ml", "material_code": pick("Pectin"), "qty_per_case": 0.02},
    ])

    return {
        "materials": materials, "stock": pd.DataFrame(stock_rows), "requirements": requirements,
        "open_po": pd.DataFrame(po_rows), "open_pr": pd.DataFrame(pr_rows),
        "transitions": transitions, "npd": npd, "npd_lines": npd_lines,
    }


def to_workbook(data: dict[str, pd.DataFrame], path_or_buffer) -> None:
    with pd.ExcelWriter(path_or_buffer, engine="openpyxl") as xw:
        for name, df in data.items():
            df.to_excel(xw, sheet_name=name, index=False)


if __name__ == "__main__":
    out = Path(__file__).parent / "data" / "sample_rm_data.xlsx"
    out.parent.mkdir(exist_ok=True)
    to_workbook(make_sample(), out)
    print(f"Wrote {out}")
