"""Synthetic data generator for the Strategic Sourcing Intelligence Engine.

ALL DATA PRODUCED BY THIS MODULE IS SYNTHETIC. "Bharat Auto Components Ltd" is
a fictitious company invented for this portfolio project. No real supplier,
buyer, contract, or transaction is represented anywhere in this dataset.

Causal chain (each stage depends only on the stage before it, never on
independent random draws in parallel):

    macro commodity/FX indices
        -> category price index      (beta-loaded on one driver index + idiosyncratic AR(1))
        -> supplier unit price        (index x supplier premium x volume discount x noise)
        -> PO lines                   (quantity x unit price, allocated across buyers/suppliers)
        -> contracts + policy flags   (attached after the fact, some deliberately non-compliant)

Named macro events and planted policy violations are logged so that downstream
detection logic can be tested against a ground truth.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from src.shared.config import PROJECT_ROOT, load_config

DATA_DIR = PROJECT_ROOT / "data" / "synthetic"

L1_FAMILIES: dict[str, list[str]] = {
    "Metals & Stampings": [
        "Cold Rolled Steel Brackets", "Stamped Chassis Parts",
        "Sheet Metal Enclosures", "Forged Steel Components",
    ],
    "Castings & Forgings": [
        "Aluminium Die Castings", "Iron Castings",
        "Forged Drivetrain Parts", "Precision Machined Components",
    ],
    "Electronics & Sensors": [
        "Wiring Harness Assemblies", "PCB Assemblies",
        "Temperature Sensors", "Pressure Sensors",
    ],
    "Polymers & Rubber": [
        "Injection Moulded Plastics", "Rubber Seals & Gaskets",
        "Foam & Insulation Parts", "Polymer Interior Trims",
    ],
    "Fasteners & Hardware": [
        "Bolts & Fasteners", "Precision Bearings", "Springs", "Clamps & Brackets",
    ],
    "Electricals": [
        "Cables & Wiring", "Relays & Switches", "Battery Components", "Lighting Assemblies",
    ],
    "Logistics & Indirect": [
        "Corrugated Packaging", "Pallets & Crates",
        "Inbound Freight Services", "Warehousing Services",
    ],
}

CATEGORY_DRIVER: dict[str, str] = {
    "Cold Rolled Steel Brackets": "steel", "Stamped Chassis Parts": "steel",
    "Sheet Metal Enclosures": "steel", "Forged Steel Components": "steel",
    "Aluminium Die Castings": "aluminium", "Iron Castings": "steel",
    "Forged Drivetrain Parts": "steel", "Precision Machined Components": "aluminium",
    "Wiring Harness Assemblies": "copper", "PCB Assemblies": "semiconductor",
    "Temperature Sensors": "semiconductor", "Pressure Sensors": "semiconductor",
    "Injection Moulded Plastics": "polymer", "Rubber Seals & Gaskets": "polymer",
    "Foam & Insulation Parts": "polymer", "Polymer Interior Trims": "polymer",
    "Bolts & Fasteners": "steel", "Precision Bearings": "steel",
    "Springs": "steel", "Clamps & Brackets": "steel",
    "Cables & Wiring": "copper", "Relays & Switches": "semiconductor",
    "Battery Components": "copper", "Lighting Assemblies": "semiconductor",
    "Corrugated Packaging": "energy", "Pallets & Crates": "labour",
    "Inbound Freight Services": "freight", "Warehousing Services": "labour",
}

# (criticality_range, substitution_range, lead_time_range_days, geo_concentration_range,
#  spend_dirichlet_alpha, hhi_dirichlet_alpha) per family — hand-tuned so Kraljic quadrants
# and HHI risk correlate with a plausible narrative (semiconductors = strategic/bottleneck,
# fasteners/logistics = non-critical/leverage).
FAMILY_PROFILE: dict[str, dict] = {
    "Metals & Stampings":      dict(crit=(2, 4), sub=(1, 3), lead=(20, 45), geo=(2, 4), spend_alpha=2.4, hhi_alpha=1.2),
    "Castings & Forgings":     dict(crit=(3, 5), sub=(3, 5), lead=(45, 90), geo=(3, 5), spend_alpha=2.0, hhi_alpha=0.55),
    "Electronics & Sensors":   dict(crit=(4, 5), sub=(4, 5), lead=(60, 120), geo=(3, 5), spend_alpha=2.6, hhi_alpha=0.45),
    "Polymers & Rubber":       dict(crit=(2, 3), sub=(1, 3), lead=(15, 30), geo=(1, 3), spend_alpha=1.3, hhi_alpha=1.8),
    "Fasteners & Hardware":    dict(crit=(1, 2), sub=(1, 2), lead=(10, 20), geo=(1, 2), spend_alpha=0.9, hhi_alpha=2.2),
    "Electricals":             dict(crit=(3, 4), sub=(2, 4), lead=(30, 60), geo=(2, 4), spend_alpha=1.4, hhi_alpha=1.0),
    "Logistics & Indirect":    dict(crit=(2, 3), sub=(1, 2), lead=(5, 15), geo=(1, 3), spend_alpha=0.7, hhi_alpha=2.0),
}

INDIA_REGIONS = ["North", "West", "South", "East"]


@dataclass
class GeneratedData:
    macro_indices: pd.DataFrame
    macro_events_log: pd.DataFrame
    categories: pd.DataFrame
    suppliers: pd.DataFrame
    supplier_category: pd.DataFrame
    category_price_index: pd.DataFrame
    po_lines: pd.DataFrame
    contracts: pd.DataFrame
    ground_truth: dict = field(default_factory=dict)


def _months(cfg: dict) -> pd.DatetimeIndex:
    start = pd.Timestamp(cfg["data_generation"]["start_date"])
    n = cfg["data_generation"]["history_months"]
    return pd.date_range(start, periods=n, freq="MS")


# ---------------------------------------------------------------------------
# Stage 1: macro indices
# ---------------------------------------------------------------------------
def generate_macro_indices(cfg: dict, rng: np.random.Generator) -> tuple[pd.DataFrame, pd.DataFrame]:
    dg = cfg["data_generation"]
    months = _months(cfg)
    names = dg["macro_indices"]["names"]
    vol = dg["macro_indices"]["monthly_vol"]
    theta = dg["macro_indices"]["mean_reversion_speed"]
    n = len(months)

    log_level = {name: np.zeros(n) for name in names}
    for name in names:
        sigma = vol[name]
        for t in range(1, n):
            shock = rng.normal(0, sigma)
            log_level[name][t] = log_level[name][t - 1] * (1 - theta) + shock

    events_rows = []
    for ev in dg["macro_events"]:
        occurrences = [ev["start_month"]]
        if ev.get("recurs_every_months"):
            m = ev["start_month"] + ev["recurs_every_months"]
            while m < n:
                occurrences.append(m)
                m += ev["recurs_every_months"]
        for start in occurrences:
            dur = ev["duration_months"]
            per_month = ev["total_log_return"] / dur
            for k in range(dur):
                t = start + k
                if 0 <= t < n:
                    log_level[ev["index"]][t] += per_month
            events_rows.append({
                "event_name": ev["name"], "index": ev["index"],
                "start_month": start, "duration_months": dur,
                "total_log_return": ev["total_log_return"],
                "start_date": months[start] if start < n else None,
            })

    levels = {name: 100.0 * np.exp(np.cumsum(log_level[name])) for name in names}
    macro_df = pd.DataFrame(levels, index=months)
    macro_df.index.name = "month_date"
    events_df = pd.DataFrame(events_rows)
    return macro_df, events_df


# ---------------------------------------------------------------------------
# Stage 2: categories, suppliers, and the link between them
# ---------------------------------------------------------------------------
def generate_categories(cfg: dict, rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    cat_id = 1
    for family, cats in L1_FAMILIES.items():
        profile = FAMILY_PROFILE[family]
        for cat_name in cats:
            rows.append({
                "category_id": f"CAT{cat_id:03d}",
                "category_name": cat_name,
                "l1_family": family,
                "driver_index": CATEGORY_DRIVER[cat_name],
                "criticality_score": rng.integers(profile["crit"][0], profile["crit"][1] + 1),
                "substitution_difficulty_score": rng.integers(profile["sub"][0], profile["sub"][1] + 1),
                "lead_time_days": int(rng.integers(profile["lead"][0], profile["lead"][1] + 1)),
                "geographic_concentration_score": rng.integers(profile["geo"][0], profile["geo"][1] + 1),
                "spend_dirichlet_alpha": profile["spend_alpha"],
                "hhi_dirichlet_alpha": profile["hhi_alpha"],
                "tooled_part_flag": family in ("Castings & Forgings", "Metals & Stampings") and rng.random() < 0.4,
                "beta_to_driver": float(rng.uniform(*cfg["data_generation"]["category_price_index"]["beta_range"])),
                "base_unit_price_inr": float(np.clip(rng.lognormal(mean=np.log(3000), sigma=1.0), 100, 50000)),
            })
            cat_id += 1
    df = pd.DataFrame(rows)
    weights = rng.dirichlet(df["spend_dirichlet_alpha"].values)
    annual_spend_target_cr = cfg["data_generation"]["annual_spend_target_cr"]
    df["annual_spend_target_cr"] = weights * annual_spend_target_cr
    return df


def generate_suppliers(cfg: dict, rng: np.random.Generator) -> pd.DataFrame:
    n = cfg["data_generation"]["n_suppliers"]
    regions = rng.choice(INDIA_REGIONS, size=n, p=[0.35, 0.3, 0.25, 0.10])
    revenue = np.clip(rng.lognormal(mean=np.log(150), sigma=1.1, size=n), 5, 5000)  # INR Cr, supplier's total revenue
    capacity = revenue * rng.uniform(0.15, 0.45, size=n)  # INR Cr/year they COULD sell to us at most
    uniqueness = rng.integers(1, 6, size=n)
    # externally-observed market intelligence: how full the supplier's OWN plant is
    # running (across all of their customers, not just us) — not derivable from our PO data.
    capacity_utilization = np.clip(rng.beta(5, 3, size=n), 0.50, 0.98)
    df = pd.DataFrame({
        "supplier_id": [f"SUP{i:04d}" for i in range(1, n + 1)],
        "supplier_name": [f"Supplier {i:04d} Pvt Ltd" for i in range(1, n + 1)],
        "region": regions,
        "annual_revenue_inr_cr": revenue,
        "capacity_inr_cr_per_year": capacity,
        "technical_uniqueness_score": uniqueness,
        "capacity_utilization": capacity_utilization,
    })
    return df


def assign_supplier_categories(
    categories: pd.DataFrame, suppliers: pd.DataFrame, cfg: dict, rng: np.random.Generator,
) -> pd.DataFrame:
    dg = cfg["data_generation"]
    sp = dg["supplier_pricing"]
    lo, hi = sp["min_suppliers_per_category"], sp["max_suppliers_per_category"]
    supplier_pool = suppliers["supplier_id"].tolist()
    n_supp = len(supplier_pool)

    links = []
    used_count = {s: 0 for s in supplier_pool}
    for _, cat in categories.iterrows():
        k = int(rng.integers(lo, hi + 1))
        k = min(k, n_supp)
        chosen = rng.choice(supplier_pool, size=k, replace=False)
        shares = rng.dirichlet(np.full(k, cat["hhi_dirichlet_alpha"]))
        order = np.argsort(-shares)
        incumbent_supplier = chosen[order[0]]
        preferred_supplier = incumbent_supplier
        entry_month = np.zeros(k, dtype=int)
        # ~15% of links represent a supplier onboarded mid-window (new supplier scenario)
        new_mask = rng.random(k) < 0.15
        new_mask[order[0]] = False  # incumbent can't be "new"
        entry_month[new_mask] = rng.integers(6, dg["history_months"] - 2, size=new_mask.sum())
        for j, supplier_id in enumerate(chosen):
            used_count[supplier_id] += 1
            links.append({
                "category_id": cat["category_id"],
                "supplier_id": supplier_id,
                "base_share": float(shares[j]),
                "is_incumbent": supplier_id == incumbent_supplier,
                "is_preferred": supplier_id == preferred_supplier,
                "entry_month": int(entry_month[j]),
            })
    link_df = pd.DataFrame(links)

    # ensure every supplier is used at least once
    unused = [s for s, c in used_count.items() if c == 0]
    if unused:
        cat_ids = categories["category_id"].tolist()
        extra = []
        for s in unused:
            cid = rng.choice(cat_ids)
            extra.append({
                "category_id": cid, "supplier_id": s, "base_share": 0.01,
                "is_incumbent": False, "is_preferred": False, "entry_month": 0,
            })
        link_df = pd.concat([link_df, pd.DataFrame(extra)], ignore_index=True)

    # renormalise shares within each category so they sum to 1
    link_df["base_share"] = link_df.groupby("category_id")["base_share"].transform(lambda s: s / s.sum())
    return link_df


# ---------------------------------------------------------------------------
# Stage 3: category price index (beta-loaded on driver + idiosyncratic AR(1))
# ---------------------------------------------------------------------------
def generate_category_price_index(
    categories: pd.DataFrame, macro_df: pd.DataFrame, cfg: dict, rng: np.random.Generator,
) -> pd.DataFrame:
    phi = cfg["data_generation"]["category_price_index"]["idiosyncratic_ar1_phi"]
    sigma = cfg["data_generation"]["category_price_index"]["idiosyncratic_ar1_sigma"]
    months = macro_df.index
    n = len(months)
    macro_log_returns = np.log(macro_df / macro_df.shift(1)).fillna(0.0)

    rows = []
    for _, cat in categories.iterrows():
        driver_ret = macro_log_returns[cat["driver_index"]].values
        idio = np.zeros(n)
        for t in range(1, n):
            idio[t] = phi * idio[t - 1] + rng.normal(0, sigma)
        cat_log_return = cat["beta_to_driver"] * driver_ret + idio
        index_level = 100.0 * np.exp(np.cumsum(cat_log_return))
        for t, month in enumerate(months):
            rows.append({"category_id": cat["category_id"], "month_date": month, "price_index": index_level[t]})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Stage 4: PO lines
# ---------------------------------------------------------------------------
def _volume_discount(value_percentile: np.ndarray, cfg: dict) -> np.ndarray:
    sp = cfg["data_generation"]["supplier_pricing"]
    max_disc, elasticity = sp["volume_discount_max"], sp["volume_discount_elasticity"]
    return max_disc * np.power(np.clip(value_percentile, 0, 1), 1 - elasticity)


def generate_po_lines(
    categories: pd.DataFrame,
    suppliers: pd.DataFrame,
    link_df: pd.DataFrame,
    cat_price_idx: pd.DataFrame,
    cfg: dict,
    rng: np.random.Generator,
) -> pd.DataFrame:
    dg = cfg["data_generation"]
    sp = dg["supplier_pricing"]
    months = _months(cfg)
    n_months = len(months)
    crore = cfg["meta"]["crore_divisor"]

    buyers = [f"BUY{i:02d}" for i in range(1, len(L1_FAMILIES) * 2 + 1)]
    family_buyers = {fam: buyers[i * 2:i * 2 + 2] for i, fam in enumerate(L1_FAMILIES)}
    family_of_cat = categories.set_index("category_id")["l1_family"].to_dict()
    base_price_of_cat = categories.set_index("category_id")["base_unit_price_inr"].to_dict()

    price_lookup = cat_price_idx.set_index(["category_id", "month_date"])["price_index"]

    target_lines_total = dg["n_po_lines_target"]
    n_categories = len(categories)

    all_lines = []
    line_seq = 1

    for _, cat in categories.iterrows():
        cid = cat["category_id"]
        cat_links = link_df[link_df["category_id"] == cid].reset_index(drop=True)
        base_price0 = price_lookup.loc[(cid, months[0])]

        # monthly category spend target, tied to price index + demand noise
        monthly_base_cr = cat["annual_spend_target_cr"] / 12.0
        monthly_noise = rng.normal(0, 0.05, size=n_months)

        # first pass: build raw (month, supplier, target_value_cr) tuples
        raw = []
        for t, month in enumerate(months):
            idx_t = price_lookup.loc[(cid, month)]
            monthly_value_cr = monthly_base_cr * (idx_t / base_price0) * (1 + monthly_noise[t])
            monthly_value_cr = max(monthly_value_cr, monthly_base_cr * 0.2)

            active = cat_links[cat_links["entry_month"] <= t]
            if active.empty:
                continue
            w = active["base_share"].values
            w = w / w.sum()
            supplier_month_value = monthly_value_cr * w
            for j, (_, link) in enumerate(active.iterrows()):
                sval = supplier_month_value[j]
                if sval <= 0:
                    continue
                n_lines = int(rng.integers(3, 9))
                splits = rng.dirichlet(np.ones(n_lines))
                for s_frac in splits:
                    raw.append({
                        "month_idx": t, "month_date": month,
                        "supplier_id": link["supplier_id"],
                        "target_value_cr": sval * s_frac,
                        "is_incumbent": link["is_incumbent"],
                    })
        raw_df = pd.DataFrame(raw)
        if raw_df.empty:
            continue

        pct = raw_df["target_value_cr"].rank(pct=True).values
        discount = _volume_discount(pct, cfg)
        premium = rng.lognormal(0, sp["premium_lognormal_sigma"], size=len(raw_df))
        # tie premium to supplier identity (same supplier -> same premium within category)
        supplier_premium_map = {}
        for s in raw_df["supplier_id"].unique():
            supplier_premium_map[s] = rng.lognormal(0, sp["premium_lognormal_sigma"])
        premium = raw_df["supplier_id"].map(supplier_premium_map).values
        noise = rng.normal(0, sp["noise_sigma"], size=len(raw_df))

        idx_vals = raw_df["month_date"].map(lambda m: price_lookup.loc[(cid, m)]).values
        unit_price = idx_vals / 100.0 * base_price0.item() ** 0 * base_price_of_cat[cid] * premium * (1 - discount) * np.exp(noise)
        # NOTE: idx_vals already carries the category's price level; base_price_of_cat sets the
        # absolute INR scale for a "unit" of this category (kept flat, price MOVEMENT is carried by idx).
        unit_price = (idx_vals / 100.0) * base_price_of_cat[cid] * premium * (1 - discount) * np.exp(noise)
        unit_price = np.clip(unit_price, 1, None)

        quantity = np.round((raw_df["target_value_cr"].values * crore) / unit_price).astype(np.int64)
        quantity = np.clip(quantity, 1, None)
        line_value_cr = quantity * unit_price / crore

        family = family_of_cat[cid]
        buyer_choices = family_buyers[family]
        buyer_ids = rng.choice(buyer_choices, size=len(raw_df))

        day_jitter = rng.integers(0, 28, size=len(raw_df))
        po_dates = [months[m] + timedelta(days=int(d)) for m, d in zip(raw_df["month_idx"], day_jitter)]

        for i in range(len(raw_df)):
            all_lines.append({
                "po_line_id": f"POL{line_seq:06d}",
                "po_id": f"PO{line_seq // 3 + 1:06d}",
                "po_date": po_dates[i],
                "buyer_id": buyer_ids[i],
                "category_id": cid,
                "supplier_id": raw_df.iloc[i]["supplier_id"],
                "quantity": int(quantity[i]),
                "unit_price_inr": float(unit_price[i]),
                "line_value_inr_cr": float(line_value_cr[i]),
            })
            line_seq += 1

    po_df = pd.DataFrame(all_lines)
    po_df = po_df.sort_values("po_date").reset_index(drop=True)

    # keep dataset size close to target by uniform subsampling if we overshot
    if len(po_df) > target_lines_total * 1.15:
        keep_frac = target_lines_total / len(po_df)
        keep_mask = rng.random(len(po_df)) < keep_frac
        po_df = po_df[keep_mask].reset_index(drop=True)

    return po_df


# ---------------------------------------------------------------------------
# Stage 5: contracts
# ---------------------------------------------------------------------------
def generate_contracts(
    categories: pd.DataFrame, link_df: pd.DataFrame, cfg: dict, rng: np.random.Generator,
) -> pd.DataFrame:
    n_contracts = cfg["data_generation"]["n_contracts"]
    as_of = pd.Timestamp(cfg["contracts"]["as_of_date"])
    notice_default = cfg["contracts"]["notice_period_days_default"]

    # rank supplier-category links by base_share within category, take top-N per category
    ranked = link_df.sort_values(["category_id", "base_share"], ascending=[True, False])
    ranked["rank_in_cat"] = ranked.groupby("category_id").cumcount()
    n_cats = categories["category_id"].nunique()
    per_cat_quota = max(1, n_contracts // n_cats)
    candidates = ranked[ranked["rank_in_cat"] < per_cat_quota + 1].copy()
    if len(candidates) > n_contracts:
        candidates = candidates.sample(n=n_contracts, random_state=int(rng.integers(0, 1_000_000)))

    tooled_lookup = categories.set_index("category_id")["tooled_part_flag"].to_dict()

    rows = []
    for i, (_, row) in enumerate(candidates.iterrows(), start=1):
        duration_months = int(rng.choice([12, 24, 36], p=[0.15, 0.40, 0.45]))
        start_offset_months = int(rng.integers(-9, 10))
        start_date = as_of - pd.DateOffset(months=24) + pd.DateOffset(months=start_offset_months)
        end_date = start_date + pd.DateOffset(months=duration_months)
        rows.append({
            "contract_id": f"CTR{i:04d}",
            "category_id": row["category_id"],
            "supplier_id": row["supplier_id"],
            "start_date": start_date,
            "end_date": end_date,
            "duration_months": duration_months,
            "notice_period_days": notice_default + int(rng.choice([-15, 0, 15, 30])),
            "auto_renew": bool(rng.random() < 0.4),
            "price_terms": rng.choice(["Fixed", "Index-linked"], p=[0.55, 0.45]),
            "is_incumbent": bool(row["is_incumbent"]),
            "tooled_part_flag": bool(tooled_lookup.get(row["category_id"], False)),
        })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# Stage 6: plant policy violations, log ground truth
# ---------------------------------------------------------------------------
def plant_violations(
    po_df: pd.DataFrame, contracts_df: pd.DataFrame, link_df: pd.DataFrame, cfg: dict, rng: np.random.Generator,
) -> tuple[pd.DataFrame, dict]:
    pv = cfg["data_generation"]["policy_violations"]
    crore = cfg["meta"]["crore_divisor"]
    lakh = crore / 100.0        # 1 lakh in absolute INR (used to size synthetic line values)
    lakh_in_cr = 0.01           # 1 lakh expressed in INR-crore units (1 crore = 100 lakh)

    po = po_df.copy()
    po["is_gt_split_po_leg"] = False
    po["gt_split_group_id"] = ""
    po["is_gt_off_contract"] = False
    po["is_gt_single_quote"] = False
    po["n_quotes"] = rng.integers(3, 6, size=len(po))

    ground_truth: dict = {}

    # --- R1: split PO ------------------------------------------------------
    thr_split = pv["split_po"]["approval_threshold_inr_lakh"] * lakh_in_cr
    eligible = po[po["line_value_inr_cr"] >= thr_split].index.tolist()
    n_to_split = int(len(eligible) * pv["split_po"]["rate_of_eligible_pos"])
    chosen = rng.choice(eligible, size=min(n_to_split, len(eligible)), replace=False) if eligible else []

    new_rows = []
    drop_idx = []
    split_groups = []
    seq = po["po_line_id"].str.extract(r"(\d+)").astype(int).max().iloc[0] + 1

    for gi, idx in enumerate(chosen, start=1):
        orig = po.loc[idx]
        window = pv["split_po"]["split_window_days"]
        # enough legs, even split, to guarantee every leg clears under the threshold
        # regardless of how large the original order was (with an 85% safety margin)
        min_legs_needed = int(np.ceil(orig["line_value_inr_cr"] / (thr_split * 0.85)))
        n_legs = max(int(rng.choice(pv["split_po"]["split_legs"])), min_legs_needed, 2)
        leg_fracs = rng.dirichlet(np.ones(n_legs))
        if (leg_fracs * orig["line_value_inr_cr"]).max() >= thr_split:
            leg_fracs = np.full(n_legs, 1.0 / n_legs)
        group_id = f"SPLITGRP{gi:04d}"
        leg_ids = []
        for k in range(n_legs):
            new_id = f"POL{seq:06d}"; seq += 1
            leg_ids.append(new_id)
            offset = int(rng.integers(0, window + 1))
            new_rows.append({
                "po_line_id": new_id,
                "po_id": orig["po_id"] + f"-S{k+1}",
                "po_date": orig["po_date"] + timedelta(days=offset),
                "buyer_id": orig["buyer_id"],
                "category_id": orig["category_id"],
                "supplier_id": orig["supplier_id"],
                "quantity": max(1, int(orig["quantity"] * leg_fracs[k])),
                "unit_price_inr": orig["unit_price_inr"],
                "line_value_inr_cr": orig["line_value_inr_cr"] * leg_fracs[k],
                "is_gt_split_po_leg": True,
                "gt_split_group_id": group_id,
                "is_gt_off_contract": False,
                "is_gt_single_quote": False,
                "n_quotes": int(orig.get("n_quotes", 3)),
            })
        drop_idx.append(idx)
        split_groups.append({"group_id": group_id, "line_ids": leg_ids,
                              "buyer_id": orig["buyer_id"], "supplier_id": orig["supplier_id"],
                              "category_id": orig["category_id"], "original_value_cr": float(orig["line_value_inr_cr"])})

    po = po.drop(index=drop_idx)
    if new_rows:
        po = pd.concat([po, pd.DataFrame(new_rows)], ignore_index=True)
    ground_truth["split_po"] = {
        "n_groups_planted": len(split_groups),
        "n_legs_planted": sum(len(g["line_ids"]) for g in split_groups),
        "groups": split_groups,
    }

    # --- R2: off-contract ----------------------------------------------------
    contracted_pairs = set(zip(contracts_df["category_id"], contracts_df["supplier_id"]))
    contracted_categories = contracts_df["category_id"].unique().tolist()
    n_cat_to_hit = max(1, int(len(contracted_categories) * pv["off_contract"]["rate_of_contracted_categories"]))
    target_cats = rng.choice(contracted_categories, size=n_cat_to_hit, replace=False)

    off_contract_lines = []
    seq = po["po_line_id"].str.extract(r"(\d+)").astype(int).max().iloc[0] + 1
    for cid in target_cats:
        cat_contracts = contracts_df[contracts_df["category_id"] == cid]
        contracted_suppliers = set(cat_contracts["supplier_id"])
        cat_suppliers = link_df[link_df["category_id"] == cid]["supplier_id"].tolist()
        non_contracted = [s for s in cat_suppliers if s not in contracted_suppliers]
        if not non_contracted:
            continue
        supplier = rng.choice(non_contracted)
        contract_row = cat_contracts.iloc[0]
        window_start = max(contract_row["start_date"], po["po_date"].min())
        window_end = min(contract_row["end_date"], po["po_date"].max())
        if window_start >= window_end:
            continue
        n_lines = int(rng.integers(4, 9))
        sample_line = po[po["category_id"] == cid].iloc[0] if (po["category_id"] == cid).any() else None
        base_price = float(sample_line["unit_price_inr"]) if sample_line is not None else 3000.0
        for _ in range(n_lines):
            span = (window_end - window_start).days
            offset = int(rng.integers(0, max(span, 1)))
            value_cr = float(np.clip(rng.lognormal(mean=np.log(0.05), sigma=0.8), 0.005, 0.3))
            qty = max(1, int(value_cr * crore / base_price))
            off_contract_lines.append({
                "po_line_id": f"POL{seq:06d}", "po_id": f"PO{seq:06d}",
                "po_date": window_start + timedelta(days=offset),
                "buyer_id": rng.choice(po["buyer_id"].unique()),
                "category_id": cid, "supplier_id": supplier,
                "quantity": qty, "unit_price_inr": base_price, "line_value_inr_cr": value_cr,
                "is_gt_split_po_leg": False, "gt_split_group_id": "",
                "is_gt_off_contract": True, "is_gt_single_quote": False,
                "n_quotes": int(rng.integers(1, 3)),
            })
            seq += 1

    if off_contract_lines:
        po = pd.concat([po, pd.DataFrame(off_contract_lines)], ignore_index=True)
    ground_truth["off_contract"] = {
        "n_categories_planted": len(target_cats),
        "n_lines_planted": len(off_contract_lines),
        "line_ids": [r["po_line_id"] for r in off_contract_lines],
    }

    # --- R3: single quote (new sourcing events) -------------------------------
    first_seen = po.sort_values("po_date").groupby(["supplier_id", "category_id"]).first().reset_index()
    thr_new = pv["single_quote"]["new_sourcing_value_threshold_inr_lakh"] * lakh_in_cr
    qualifying = first_seen[first_seen["line_value_inr_cr"] >= thr_new]
    n_to_flag = max(1, int(len(qualifying) * pv["single_quote"]["rate_of_new_sourcing_events"]))
    flagged_ids = rng.choice(qualifying["po_line_id"].values, size=min(n_to_flag, len(qualifying)), replace=False) if len(qualifying) else []

    po.loc[po["po_line_id"].isin(flagged_ids), "is_gt_single_quote"] = True
    po.loc[po["po_line_id"].isin(flagged_ids), "n_quotes"] = 1
    ground_truth["single_quote"] = {
        "n_events_qualifying": int(len(qualifying)),
        "n_events_planted": int(len(flagged_ids)),
        "line_ids": list(flagged_ids),
    }

    po = po.sort_values("po_date").reset_index(drop=True)
    return po, ground_truth


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def generate_all(config: dict | None = None, seed: int | None = None) -> GeneratedData:
    cfg = config if config is not None else load_config()
    seed = seed if seed is not None else cfg["meta"]["random_seed"]
    rng = np.random.default_rng(seed)

    macro_df, events_df = generate_macro_indices(cfg, rng)
    categories = generate_categories(cfg, rng)
    suppliers = generate_suppliers(cfg, rng)
    link_df = assign_supplier_categories(categories, suppliers, cfg, rng)
    cat_price_idx = generate_category_price_index(categories, macro_df, cfg, rng)
    po_lines = generate_po_lines(categories, suppliers, link_df, cat_price_idx, cfg, rng)
    contracts = generate_contracts(categories, link_df, cfg, rng)
    po_lines, ground_truth = plant_violations(po_lines, contracts, link_df, cfg, rng)

    return GeneratedData(
        macro_indices=macro_df, macro_events_log=events_df, categories=categories,
        suppliers=suppliers, supplier_category=link_df, category_price_index=cat_price_idx,
        po_lines=po_lines, contracts=contracts, ground_truth=ground_truth,
    )


def save_all(data: GeneratedData, out_dir: Path = DATA_DIR) -> None:
    import json
    out_dir.mkdir(parents=True, exist_ok=True)
    data.macro_indices.to_csv(out_dir / "macro_indices.csv")
    data.macro_events_log.to_csv(out_dir / "macro_events_log.csv", index=False)
    data.categories.to_csv(out_dir / "categories.csv", index=False)
    data.suppliers.to_csv(out_dir / "suppliers.csv", index=False)
    data.supplier_category.to_csv(out_dir / "supplier_category.csv", index=False)
    data.category_price_index.to_csv(out_dir / "category_price_index.csv", index=False)
    data.po_lines.to_csv(out_dir / "po_lines.csv", index=False)
    data.contracts.to_csv(out_dir / "contracts.csv", index=False)
    with (out_dir / "ground_truth_violations.json").open("w") as fh:
        json.dump(data.ground_truth, fh, indent=2, default=str)


if __name__ == "__main__":
    d = generate_all()
    save_all(d)
    print(f"po_lines: {len(d.po_lines):,}")
    print(f"contracts: {len(d.contracts):,}")
    print(f"categories: {len(d.categories)}  suppliers: {len(d.suppliers)}")
    print("ground truth:", {k: v.get("n_legs_planted", v.get("n_lines_planted", v.get("n_events_planted"))) for k, v in d.ground_truth.items()})
