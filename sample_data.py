"""Generates a fictional RM planning dataset.

All material names, codes, suppliers and numbers are made up. The data is
built relative to a planning date so the demo always shows a realistic mix
of shortages, near expiry batches and slow movers.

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
SUPPLIERS = ["Supplier Alpha", "Supplier Beta", "Supplier Gamma", "Supplier Delta", "Supplier Epsilon"]
LOCATIONS = ["RM Main Store", "RM Store 2", "3PL Warehouse", "Country Store"]


def make_sample(planning_date=None, seed: int = 7) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp(planning_date or pd.Timestamp.today()).normalize()

    # ---- materials
    mat_rows = []
    n = 10001
    for cat, names in CATALOGUE.items():
        for name in names:
            uom = "KG" if cat != "Oils" else "L"
            cost = {"Herbal Extracts": (8, 60), "Oils": (2, 12), "Chemicals": (1, 8), "Fragrances": (20, 90),
                    "Colours": (15, 70), "Food Ingredients": (1, 6)}[cat]
            mat_rows.append({
                "material_code": f"RM{n}",
                "material_desc": name,
                "category": cat,
                "uom": uom,
                "unit_cost": round(float(rng.uniform(*cost)), 2),
                "lead_time_days": int(rng.choice([15, 21, 30, 45, 60], p=[0.2, 0.25, 0.3, 0.15, 0.1])),
            })
            n += 1
    materials = pd.DataFrame(mat_rows)
    codes = materials["material_code"].tolist()

    # Give each material a "story" so the demo has a useful mix
    stories = rng.choice(
        ["healthy", "short", "critical", "po_dependent", "excess", "no_demand", "near_expiry"],
        size=len(codes), p=[0.34, 0.14, 0.08, 0.1, 0.12, 0.08, 0.14],
    )

    # ---- requirements: 3 months from the planning month
    months = pd.period_range(start.to_period("M"), periods=3, freq="M")
    req_rows, monthly = [], {}
    for code, story in zip(codes, stories):
        base = float(rng.uniform(300, 6000))
        monthly[code] = 0.0 if story == "no_demand" else base
        for k, m in enumerate(months):
            qty = 0.0 if story == "no_demand" else base * rng.uniform(0.8, 1.25)
            req_rows.append({"material_code": code, "month": m.strftime("%Y-%m"), "req_qty": round(qty)})
    requirements = pd.DataFrame(req_rows)

    # ---- stock (batches)
    stock_rows, po_rows = [], []
    po_no = 4500001
    for code, story in zip(codes, stories):
        daily = monthly[code] / 30 if monthly[code] else 50.0
        cover = {"healthy": rng.uniform(50, 75), "short": rng.uniform(20, 40), "critical": rng.uniform(3, 12),
                 "po_dependent": rng.uniform(15, 35), "excess": rng.uniform(220, 400),
                 "no_demand": rng.uniform(20, 120), "near_expiry": rng.uniform(40, 90)}[story]
        total = daily * cover
        n_batches = int(rng.integers(1, 4))
        splits = rng.dirichlet(np.ones(n_batches)) * total
        for b, q in enumerate(splits):
            if story == "near_expiry" and b == 0:
                days_left = int(rng.choice([-10, 12, 25, 45, 75]))
            elif story in ("excess", "no_demand") and b == 0:
                days_left = int(rng.integers(60, 200))
            else:
                days_left = int(rng.integers(150, 720))
            stype = rng.choice(["Unrestricted", "Unrestricted", "Unrestricted", "QI", "Blocked"], p=[0.5, 0.2, 0.15, 0.1, 0.05])
            stock_rows.append({
                "material_code": code,
                "batch": f"B{rng.integers(100000, 999999)}",
                "location": rng.choice(LOCATIONS, p=[0.55, 0.2, 0.15, 0.1]),
                "stock_type": stype,
                "qty": round(float(q), 1),
                "expiry_date": (start + pd.Timedelta(days=days_left)).date(),
            })

        # ---- open POs
        if story in ("po_dependent", "short", "critical", "healthy") and monthly[code]:
            if story == "po_dependent":
                eta = start + pd.Timedelta(days=int(cover) - int(rng.integers(3, 10)))
                qty = monthly[code] * 1.5
            elif story == "critical":
                eta = start + pd.Timedelta(days=int(rng.integers(-5, 40)))   # some overdue
                qty = monthly[code] * 0.5
            elif story == "short":
                eta = start + pd.Timedelta(days=int(rng.integers(35, 70)))
                qty = monthly[code] * 0.8
            else:
                if rng.random() < 0.5:
                    continue
                eta = start + pd.Timedelta(days=int(rng.integers(30, 60)))
                qty = monthly[code]
            po_rows.append({"material_code": code, "po_number": str(po_no), "qty": round(float(qty)),
                            "eta": eta.date(), "supplier": rng.choice(SUPPLIERS)})
            po_no += 1

    return {
        "materials": materials,
        "stock": pd.DataFrame(stock_rows),
        "requirements": requirements,
        "open_po": pd.DataFrame(po_rows),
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
