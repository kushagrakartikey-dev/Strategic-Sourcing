"""Pipeline orchestration — runs all five modules end to end.

Single entry point (`run_pipeline`) used by run_demo.py, the Dash app, the
Excel export, and the HTML report, so every surface is built from the exact
same run. The validation register is reset at the start of every call so
findings never accumulate across runs.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.shared.config import PROJECT_ROOT, load_config
from src.shared.logging_setup import get_logger
from src.shared.validation import ValidationRegister
from src.sourcing import award_optimizer as ao
from src.sourcing import contracts as ct
from src.sourcing import data_generator as dg
from src.sourcing import kraljic as kj
from src.sourcing import negotiation as ng
from src.sourcing import spend_cube as sc

logger = get_logger("pipeline")

VALIDATION_REPORT_PATH = PROJECT_ROOT / "outputs" / "reports" / "validation_report.json"


def _load_or_generate(cfg: dict, regenerate: bool) -> dg.GeneratedData:
    if not regenerate and dg.DATA_DIR.exists() and (dg.DATA_DIR / "po_lines.csv").exists():
        logger.info("Loading previously generated synthetic data from %s", dg.DATA_DIR)
        po_lines = pd.read_csv(dg.DATA_DIR / "po_lines.csv", parse_dates=["po_date"])
        categories = pd.read_csv(dg.DATA_DIR / "categories.csv")
        suppliers = pd.read_csv(dg.DATA_DIR / "suppliers.csv")
        supplier_category = pd.read_csv(dg.DATA_DIR / "supplier_category.csv")
        category_price_index = pd.read_csv(dg.DATA_DIR / "category_price_index.csv", parse_dates=["month_date"])
        contracts = pd.read_csv(dg.DATA_DIR / "contracts.csv", parse_dates=["start_date", "end_date"])
        macro_indices = pd.read_csv(dg.DATA_DIR / "macro_indices.csv", index_col=0, parse_dates=True)
        macro_events_log = pd.read_csv(dg.DATA_DIR / "macro_events_log.csv")
        import json
        ground_truth = json.load((dg.DATA_DIR / "ground_truth_violations.json").open())
        return dg.GeneratedData(
            macro_indices=macro_indices, macro_events_log=macro_events_log, categories=categories,
            suppliers=suppliers, supplier_category=supplier_category, category_price_index=category_price_index,
            po_lines=po_lines, contracts=contracts, ground_truth=ground_truth,
        )

    logger.info("Generating fresh synthetic data (seed=%s)", cfg["meta"]["random_seed"])
    data = dg.generate_all(cfg)
    dg.save_all(data)
    return data


def run_pipeline(regenerate: bool = True, config: dict | None = None) -> dict:
    cfg = config if config is not None else load_config()
    register = ValidationRegister()

    data = _load_or_generate(cfg, regenerate)

    logger.info("Building spend cube (%s PO lines)", len(data.po_lines))
    cube = sc.build_cube(data.po_lines, data.categories, data.suppliers)

    hhi_df = sc.compute_hhi(cube, cfg, register)
    pareto_df = sc.compute_pareto(cube, "category_id")
    pareto_bands = sc.pareto_bands(pareto_df, cfg["spend_cube"]["pareto"]["thresholds"])

    months_sorted = cube["fiscal_month"].sort_values().unique()
    mid = len(months_sorted) // 2
    period0_mask = cube["fiscal_month"] < months_sorted[mid]
    period1_mask = ~period0_mask

    pvm_df = sc.compute_pvm_decomposition(cube, cfg, register, period0_mask, period1_mask)
    tail_df = sc.compute_tail_spend(cube, cfg)

    logger.info("Running compliance engine")
    compliance = sc.run_compliance_engine(cube, data.contracts, data.supplier_category, tail_df, cfg, register)

    logger.info("Running Kraljic classifier")
    kraljic_result = kj.run_kraljic(data.categories, hhi_df, cfg, register)

    logger.info("Scoring negotiation leverage")
    negotiation_df = ng.run_negotiation(
        cube, data.supplier_category, data.suppliers, data.categories,
        kraljic_result["classified"], period0_mask, period1_mask, cfg, register,
    )

    logger.info("Building contract pipeline")
    contracts_result = ct.run_contracts(
        cube, data.contracts, data.category_price_index, kraljic_result["classified"], negotiation_df, cfg, register,
    )

    logger.info("Solving award optimiser MILPs (this can take a minute)")
    award_result = ao.run_award_optimizer(
        cube, data.supplier_category, kraljic_result["classified"], data.suppliers, data.categories, cfg, register,
    )

    VALIDATION_REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    register.save(VALIDATION_REPORT_PATH)
    logger.info("Validation: %s (%d errors, %d warnings)", register.summary()["status"],
                register.summary()["n_errors"], register.summary()["n_warnings"])

    return {
        "cfg": cfg,
        "data": data,
        "cube": cube,
        "hhi": hhi_df,
        "pareto": pareto_df,
        "pareto_bands": pareto_bands,
        "pvm": pvm_df,
        "tail": tail_df,
        "compliance": compliance,
        "kraljic": kraljic_result,
        "negotiation": negotiation_df,
        "contracts": contracts_result,
        "award": award_result,
        "register": register,
        "period0_mask": period0_mask,
        "period1_mask": period1_mask,
    }


if __name__ == "__main__":
    results = run_pipeline(regenerate=True)
    print(results["register"].summary())
